// Carte des lieux (#18) : point d'entrée du module.
//
// Le module ne parle qu'à l'API (GET /api/v1/carte, et /api/v1/personnes pour la
// recherche). La page lui fournit un point de montage, l'élément [data-carte], dont les
// attributs data-* donnent les URL, la personne de départ et les réglages (voir
// apps/core/templates/core/map.html et docs/architecture.md). Seule autre ressource
// demandée par le navigateur : les tuiles du fond de carte (data-tiles).
//
// Sans personne, la carte montre tous les lieux ; avec une personne, ceux de sa lignée
// (les deux branches, ou les ascendants, ou les descendants, sur N générations). Un clic
// sur un lieu ouvre le panneau de ses événements. L'adresse de la page suit (history) :
// la personne et les réglages (une entrée d'historique par changement), le lieu
// sélectionné (?lieu=, sans nouvelle entrée).

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { setUpSearch } from "../shared/search.js";
import { createPanel } from "./panel.js";
import { placesWithEvents } from "./places.js";
import { createView } from "./view.js";

for (const mount of document.querySelectorAll("[data-carte]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ; null s'il est vide ou invalide. */
function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

/** « 1 événement », « 3 événements ». */
function plural(count, word) {
  return `${count} ${word}${count > 1 ? "s" : ""}`;
}

function start(mount) {
  const config = {
    api: mount.dataset.api,
    search: mount.dataset.search,
    tiles: mount.dataset.tiles,
    personUrl: mount.dataset.personUrl,
    pageUrl: mount.dataset.pageUrl,
    wholeUrl: mount.dataset.wholeUrl,
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const ui = {
    title: role("title"),
    controls: role("controls"),
    status: role("status"),
    tilesStatus: role("tiles-status"),
    map: role("map"),
    help: role("help"),
    lineage: role("lineage"),
    branch: role("branch"),
    generations: role("generations"),
    generationsValue: role("generations-value"),
    whole: role("whole"),
    fit: role("fit")?.querySelector("button"),
    zoomIn: role("zoom-in")?.querySelector("button"),
    zoomOut: role("zoom-out")?.querySelector("button"),
    toggle: role("toggle"),
    box: role("box"),
    toggleName: role("toggle-name"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.map) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  ui.controls?.removeAttribute("hidden");
  ui.map.removeAttribute("hidden");
  ui.help?.removeAttribute("hidden");

  let state = {
    person: integer(mount.dataset.person),
    branch: mount.dataset.branch || null,
    generations: integer(mount.dataset.generations),
    place: integer(new URLSearchParams(location.search).get("lieu")),
  };
  let request = null;
  let places = new Map();
  // Noms connus des personnes choisies (titre d'une carte sans événement localisé).
  const names = new Map();
  if (state.person !== null) names.set(state.person, mount.dataset.personName);
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const view = createView(ui.map, {
    tiles: config.tiles,
    onSelect: (placeId) => select(placeId, { focus: true }),
    onBackground: () => select(null),
    onTilesError: () => {
      if (ui.tilesStatus) ui.tilesStatus.hidden = false;
    },
  });

  const panel = createPanel(role, config, {
    onCenter: (person) => navigate({ ...state, person: person.id, place: null }),
    onClose: () => select(null),
  });

  function pageUrl({ person, branch, generations, place }) {
    const params = new URLSearchParams();
    if (person !== null) {
      if (branch !== null) params.set("branche", branch);
      if (generations !== null) params.set("generations", generations);
    }
    if (place !== null) params.set("lieu", place);
    const url = person === null ? config.wholeUrl : urlFor(config.pageUrl, person);
    return params.size ? `${url}?${params}` : url;
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  /** Sélectionne un lieu (null : ferme le panneau), sans nouvelle entrée d'historique. */
  function select(placeId, { focus = false } = {}) {
    state = { ...state, place: placeId };
    history.replaceState(state, "", pageUrl(state));
    showSelection(focus);
  }

  function showSelection(focus) {
    const entry = state.place !== null ? places.get(state.place) : null;
    view.select(entry ? state.place : null);
    if (entry) {
      panel?.show(entry, { focus });
      view.keepVisible(state.place);
    } else {
      panel?.hide();
      view.keepVisible(null);
    }
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Titre et réglages d'après la réponse (null : en cas d'erreur). */
  function showHeader(data) {
    const root = data?.persons.find((person) => person.id === state.person);
    // Une personne sans aucun événement localisé n'est pas dans la réponse : son nom
    // reste celui que la page ou la recherche a déjà donné.
    const name = root?.display_name ?? (state.person !== null ? names.get(state.person) : null);
    if (root) names.set(root.id, root.display_name);
    // Dans la page, le nom suffit ; sans personne, le titre n'est lu que par les lecteurs
    // d'écran (l'en-tête montre déjà « Carte »).
    if (ui.title) {
      ui.title.textContent = name ?? "Carte";
      ui.title.className = name ? "px-2 text-lg font-medium" : "sr-only";
    }
    if (ui.toggleName) ui.toggleName.textContent = name ?? "";
    document.title = `${name ? `Carte · ${name}` : "Carte"}${titleSuffix}`;
    if (ui.lineage) ui.lineage.hidden = state.person === null;
    if (ui.whole) ui.whole.hidden = state.person === null;
    if (ui.branch) ui.branch.value = state.branch ?? "";
    if (ui.generations && data?.filter) ui.generations.value = data.filter.generations;
    if (ui.generationsValue && ui.generations) ui.generationsValue.textContent = ui.generations.value;
  }

  function statusText({ summary }, count) {
    const parts = [`${plural(summary.located, "événement")} sur ${count} lieu${count > 1 ? "x" : ""}`];
    if (summary.approximate) parts.push(`dont ${summary.approximate} en position approchée`);
    const missing = [];
    if (summary.without_place) missing.push(`${summary.without_place} sans lieu`);
    if (summary.without_coordinates) {
      missing.push(`${summary.without_coordinates} dont le lieu n'a pas de coordonnées`);
    }
    let text = `${parts.join(", ")}.`;
    if (missing.length) text += ` Absents de la carte : ${missing.join(", ")}.`;
    if (summary.truncated) {
      text += ` Seuls les ${summary.limit} événements les plus anciens ayant un lieu sont examinés.`;
    }
    return text;
  }

  /** Charge et dessine la carte de l'état courant ; annule un chargement en cours. */
  async function load() {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement de la carte…");
    try {
      const data = await getJSON(
        config.api,
        current.person === null
          ? {}
          : { personne: current.person, branche: current.branch, generations: current.generations },
        { signal },
      );
      const list = placesWithEvents(data);
      places = new Map(list.map((entry) => [entry.place.id, entry]));
      showHeader(data);
      view.render(list);
      // Un lieu sélectionné absent de la nouvelle carte est oublié.
      if (state.place !== null && !places.has(state.place)) {
        state = { ...state, place: null };
        history.replaceState(state, "", pageUrl(state));
      }
      showSelection(false);
      setStatus(statusText(data, list.length));
    } catch (error) {
      if (error.name === "AbortError") return;
      places = new Map();
      view.render([]);
      showSelection(false);
      showHeader(null);
      setStatus(error instanceof ApiError ? error.message : "La carte n'a pas pu être affichée.", true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  // Précédent et suivant du navigateur.
  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { place: null, ...event.state };
    load();
  });

  // Échap ferme le panneau (sauf dans la liste de recherche, qui gère sa propre Échap).
  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || state.place === null) return;
    if (ui.searchForm?.contains(event.target)) return;
    select(null);
  });

  ui.branch?.addEventListener("change", () => {
    navigate({ ...state, branch: ui.branch.value || null, place: null });
  });
  ui.generations?.addEventListener("input", () => {
    if (ui.generationsValue) ui.generationsValue.textContent = ui.generations.value;
  });
  ui.generations?.addEventListener("change", () => {
    navigate({ ...state, generations: integer(ui.generations.value), place: null });
  });
  ui.whole?.querySelector("button")?.addEventListener("click", () => {
    navigate({ ...state, person: null, place: null });
  });
  ui.fit?.addEventListener("click", () => view.fit());
  ui.zoomIn?.addEventListener("click", () => view.zoomIn());
  ui.zoomOut?.addEventListener("click", () => view.zoomOut());

  // Petit écran : la boîte des commandes s'ouvre et se referme par le bouton loupe (les
  // classes « sm: » la gardent ouverte sur grand écran).
  function openBox(open) {
    ui.box?.classList.toggle("hidden", !open);
    ui.box?.classList.toggle("flex", open);
    ui.toggle?.setAttribute("aria-expanded", String(open));
  }
  ui.toggle?.addEventListener("click", () => {
    const open = ui.toggle.getAttribute("aria-expanded") !== "true";
    openBox(open);
    if (open) ui.searchInput?.focus();
  });

  setUpSearch(config, ui, (person) => {
    names.set(person.id, person.display_name);
    openBox(false);
    navigate({ ...state, person: person.id, place: null });
  });

  history.replaceState(state, "", location.href);
  load().then(() => {
    // Lien partagé avec ?lieu= : le marqueur est sorti de son groupe.
    if (state.place !== null) view.reveal(state.place);
  });
}
