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
//
// Chemin de parenté (#68) : l'outil (shared/kinship.js) est dans la carte de droite, sous le
// lieu. Un lien trouvé, la carte ne montre que les lieux des personnes du chemin, prises
// dans toute la base (la lignée affichée ne les contient pas forcément). Les deux
// personnes sont dans l'adresse (?de=, ?a=). Changer de lignée ferme le lien.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { createKinshipTool, readKinship, writeKinship } from "../shared/kinship.js";
import { setUpSearch } from "../shared/search.js";
import { createPanel } from "./panel.js";
import { placesOfPersons, placesWithEvents } from "./places.js";
import { createView } from "./view.js";

for (const mount of document.querySelectorAll("[data-carte]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ; null s'il est vide ou invalide. */
function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

// Événements examinés pour le chemin de parenté : le plus que l'API accepte.
const PATH_EVENT_LIMIT = 10000;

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
    kinship: mount.dataset.kinship,
    person: mount.dataset.personApi,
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
    kinshipOpen: role("kinship-open")?.querySelector("button"),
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
    ...readKinship(location.search),
  };
  let request = null;
  let places = new Map();
  // La lignée chargée : ses lieux et son décompte, montrés sans lien de parenté.
  let base = { list: [], status: "" };
  // Tous les événements de la base, chargés au premier chemin de parenté (une promesse),
  // puis gardés ; null tant qu'ils n'ont pas été demandés.
  let everything = null;
  let everythingData = null;
  // Vrai quand la carte montre les lieux d'un chemin.
  let onPath = false;
  // Noms connus des personnes choisies (titre d'une carte sans événement localisé).
  const names = new Map();
  if (state.person !== null) names.set(state.person, mount.dataset.personName);
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const view = createView(ui.map, {
    tiles: config.tiles,
    onSelect: (placeId) => select(placeId, { focus: true }),
    // Un clic dans le vide efface tout : le lieu et le lien de parenté. Sauf quand l'outil
    // attend une personne : le clic l'a seulement manquée.
    onBackground: () => {
      if (!kinship?.isAiming()) clear();
    },
    onTilesError: () => {
      if (ui.tilesStatus) ui.tilesStatus.hidden = false;
    },
  });

  const panel = createPanel(role, config, {
    onCenter: (person) => explore({ person: person.id }),
    onClose: () => clear(),
    onKinship: config.kinship ? (person, add) => choose(person, add) : null,
    // Un nom : la fiche, sauf si l'outil attend une personne ou avec Ctrl (la seconde).
    onName: (person, add) => {
      if (!kinship || !(add || kinship.isAiming())) return false;
      choose(person, add);
      return true;
    },
  });

  const kinship = createKinshipTool(role, config, {
    onChange: () => draw(),
    onState: (people) => {
      state = { ...state, ...people };
      history.replaceState(state, "", pageUrl(state));
      showSelection(false);
    },
    onSelect: (person) => showPerson(person),
  });
  if (!kinship) role("kinship-open")?.setAttribute("hidden", "");
  // Sur la carte, les personnes sont dans la carte d'un lieu.
  for (const name of ["de", "a"]) {
    const hint = role(`kinship-${name}-hint`);
    if (hint) hint.textContent = "Cliquez sur un marqueur, puis sur une personne du lieu.";
  }

  /** Ferme la carte : le lieu, et le lien de parenté avec lui. */
  function clear() {
    kinship?.close();
    select(null);
  }

  /**
   * Une personne choisie dans la carte d'un lieu : pour la place de l'outil qui l'attend,
   * s'il y en a une. Sinon elle devient la première personne d'un nouveau lien ; avec
   * Ctrl, la seconde.
   */
  function choose(person, add) {
    if (!kinship.take(person)) {
      const first = kinship.isOpen() ? kinship.state().de : null;
      if (first === null) {
        panel?.showBlank();
        if (state.place !== null) showSelection(false);
        kinship.pick(person);
      } else if (!add) {
        kinship.set({ de: person.id, a: null }, { notify: true });
      } else if (first !== person.id) {
        kinship.set({ de: first, a: person.id }, { notify: true });
      }
    }
    // L'outil est au bas de la carte : le fait défiler jusqu'à la vue.
    requestAnimationFrame(() => role("kinship")?.scrollIntoView({ block: "nearest" }));
  }

  /** Les personnes du chemin trouvé, ou null sans chemin. */
  function pathIds() {
    const chain = kinship?.result()?.chain;
    return chain?.length ? new Set(chain.flatMap((step) => step.persons)) : null;
  }

  /** Cadre la carte sur les lieux d'une personne du chemin. */
  function showPerson(person) {
    const ids = [...places.values()]
      .filter(({ events }) => events.some((e) => e.subjects.some((s) => s.id === person.id)))
      .map(({ place }) => place.id);
    view.focusPlaces(ids, role("panel"));
  }

  /** Change de lignée (recherche, réglages) : le lien de parenté, qui la masquait, se ferme. */
  function explore(changes) {
    const next = { ...state, ...changes, place: null, de: null, a: null };
    // La nouvelle entrée d'abord : fermer l'outil réécrit l'entrée courante, et « Précédent »
    // doit retrouver le lien.
    navigate(next);
    kinship?.close();
  }

  function pageUrl({ person, branch, generations, place, de, a }) {
    const params = new URLSearchParams();
    if (person !== null) {
      if (branch !== null) params.set("branche", branch);
      if (generations !== null) params.set("generations", generations);
    }
    if (place !== null) params.set("lieu", place);
    writeKinship(params, { de, a });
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
      view.keepVisible(state.place, role("panel"));
    } else if (kinship?.isOpen()) {
      panel?.showBlank();
    } else {
      panel?.hide();
    }
  }

  /** Dessine les lieux à montrer : ceux du chemin de parenté s'il y en a un, sinon la lignée. */
  function draw() {
    const ids = pathIds();
    if (ids && !everythingData) {
      loadEverything();
      return;
    }
    if (!ids && !onPath) return;
    show(ids);
  }

  /** `ids` : les personnes du chemin, ou null pour la lignée. */
  function show(ids) {
    onPath = Boolean(ids);
    const list = ids ? placesOfPersons(everythingData, ids) : base.list;
    places = new Map(list.map((entry) => [entry.place.id, entry]));
    // Un lieu sélectionné absent de la nouvelle carte est oublié (sauf si un chemin est
    // encore attendu : il peut l'avoir).
    const waiting = !ids && Boolean(kinship?.state().a) && !kinship.result();
    if (state.place !== null && !places.has(state.place) && !waiting) {
      state = { ...state, place: null };
      history.replaceState(state, "", pageUrl(state));
    }
    showSelection(false);
    view.render(list, role("panel"));
    view.select(places.has(state.place) ? state.place : null);
    setStatus(ids ? pathStatus(ids, list) : base.status);
  }

  async function loadEverything() {
    everything ??= getJSON(config.api, { limite: PATH_EVENT_LIMIT });
    setStatus("Chargement des lieux du chemin…");
    try {
      everythingData = await everything;
      draw();
    } catch (error) {
      everything = null;
      setStatus(error instanceof ApiError ? error.message : "Les lieux du chemin n'ont pas pu être affichés.", true);
      if (!(error instanceof ApiError)) console.error(error);
    }
  }

  function pathStatus(ids, list) {
    const events = list.flatMap((entry) => entry.events);
    const located = new Set(events.flatMap((event) => event.subjects.map((person) => person.id)));
    const count = events.length;
    let text = `Chemin de parenté (${plural(ids.size, "personne")}) : ${plural(count, "événement")} sur ${list.length} lieu${list.length > 1 ? "x" : ""}.`;
    const without = kinship
      .result()
      .persons.filter((person) => ids.has(person.id) && !located.has(person.id))
      .map((person) => person.display_name);
    if (without.length) text += ` Aucun lieu sur la carte pour ${without.join(", ")}.`;
    if (everythingData.summary.truncated) {
      text += ` Seuls les ${everythingData.summary.limit} événements les plus anciens ayant un lieu sont examinés.`;
    }
    return text;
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
      base = { list, status: statusText(data, list.length) };
      showHeader(data);
      // Un chemin de parenté déjà trouvé reste affiché.
      show(everythingData ? pathIds() : null);
      // Sinon les événements de toute la base restent à charger.
      if (!everythingData) draw();
    } catch (error) {
      if (error.name === "AbortError") return;
      places = new Map();
      base = { list: [], status: "" };
      onPath = false;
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
    state = { place: null, de: null, a: null, ...event.state };
    // Le lien de parenté suit l'entrée d'historique.
    if (kinship) {
      const { de, a } = state;
      if (de === null && a === null) kinship.close();
      else kinship.set({ de, a });
    }
    load();
  });

  // Échap ferme le panneau (sauf dans la liste de recherche, qui gère sa propre Échap).
  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || (state.place === null && !kinship?.isOpen())) return;
    if (ui.searchForm?.contains(event.target)) return;
    // composedPath : la liste d'une recherche a pu retirer l'élément visé entre-temps.
    if (event.composedPath().includes(role("kinship"))) return;
    clear();
  });

  ui.branch?.addEventListener("change", () => {
    explore({ branch: ui.branch.value || null });
  });
  ui.generations?.addEventListener("input", () => {
    if (ui.generationsValue) ui.generationsValue.textContent = ui.generations.value;
  });
  ui.generations?.addEventListener("change", () => {
    explore({ generations: integer(ui.generations.value) });
  });
  ui.whole?.querySelector("button")?.addEventListener("click", () => {
    explore({ person: null });
  });
  ui.fit?.addEventListener("click", () => view.fit(role("panel")));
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

  ui.kinshipOpen?.addEventListener("click", () => {
    if (!kinship) return;
    openBox(false);
    if (kinship.isOpen()) return;
    panel?.showBlank();
    kinship.open();
  });

  setUpSearch(config, ui, (person) => {
    names.set(person.id, person.display_name);
    openBox(false);
    explore({ person: person.id });
  });

  history.replaceState(state, "", location.href);
  kinship?.set({ de: state.de, a: state.a });
  showSelection(false);
  load().then(() => {
    // Lien partagé avec ?lieu= : le marqueur est sorti de son groupe.
    if (state.place !== null) view.reveal(state.place);
  });
}
