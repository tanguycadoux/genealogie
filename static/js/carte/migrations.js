// Migrations (#19) : point d'entrée de la page.
//
// Elle lit la même API que la carte des lieux (GET /api/v1/carte) et en tire les
// parcours des personnes (journeys.js). Sans année, tous les trajets ; avec une année
// (?annee=), les trajets faits jusque-là et la répartition de la famille alors. Changer
// d'année ne recharge rien. L'adresse suit comme sur la carte des lieux.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { depthSetting, labelDepth, showDepthSlider } from "../shared/depth.js";
import { setUpSearch } from "../shared/search.js";
import { births, journeys, snapshot, yearRange } from "./journeys.js";
import { createView } from "./migrations-view.js";
import { createPanel } from "./panel.js";
import { placesWithEvents } from "./places.js";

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
    allGenerations: integer(mount.dataset.allGenerations),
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
    timebar: role("timebar"),
    year: role("year"),
    yearValue: role("year-value"),
    allYears: role("all-years")?.querySelector("button"),
    filiations: role("filiations"),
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
    year: integer(new URLSearchParams(location.search).get("annee")),
    filiations: new URLSearchParams(location.search).get("filiations") !== "non",
  };
  let request = null;
  let places = new Map();
  let list = [];
  let summary = null;
  let links = [];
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

  function pageUrl({ person, branch, generations, place, year, filiations }) {
    const params = new URLSearchParams();
    if (person !== null) {
      if (branch !== null) params.set("branche", branch);
      if (generations !== null) params.set("generations", generations);
    }
    if (year !== null) params.set("annee", year);
    if (!filiations) params.set("filiations", "non");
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
    } else {
      panel?.hide();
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
    // d'écran (le menu de l'en-tête suffit).
    if (ui.title) {
      ui.title.textContent = name ?? "Migrations";
      ui.title.className = name ? "px-2 text-lg font-medium" : "sr-only";
    }
    if (ui.toggleName) ui.toggleName.textContent = name ?? "";
    document.title = `${name ? `Migrations · ${name}` : "Migrations"}${titleSuffix}`;
    if (ui.lineage) ui.lineage.hidden = state.person === null;
    if (ui.whole) ui.whole.hidden = state.person === null;
    if (ui.branch) ui.branch.value = state.branch ?? "";
    if (ui.generations && data?.filter) {
      showDepthSlider(ui.generations, ui.generationsValue, {
        setting: state.generations,
        known: data.filter.depth,
        all: "toutes",
      });
    }
  }

  function statusText({ people, moveCount, undated }) {
    let text =
      state.year === null
        ? `${plural(people, "personne")}, ${plural(moveCount, "déplacement")}.`
        : `En ${state.year} : ${plural(people, "personne")} sur la carte, ${plural(moveCount, "déplacement")} depuis le début.`;
    if (state.year !== null && undated) {
      text += ` ${plural(undated, "personne")} sans aucune date : visible${undated > 1 ? "s" : ""} seulement sur toute la période.`;
    }
    if (!list.length) text = "Aucun événement localisé : rien à montrer.";
    if (summary?.truncated) {
      text += ` Seuls les ${summary.limit} événements les plus anciens ayant un lieu sont examinés.`;
    }
    return text;
  }

  /** Dessine l'année de l'état courant (ou toute la période), sans rien recharger. */
  function draw() {
    const range = yearRange(list);
    if (state.year !== null && range) {
      state = { ...state, year: Math.min(Math.max(state.year, range.min), range.max) };
    } else {
      state = { ...state, year: null };
    }
    if (ui.timebar) ui.timebar.hidden = !range;
    if (ui.year && range) {
      ui.year.min = range.min;
      ui.year.max = range.max;
      ui.year.value = state.year ?? range.max;
    }
    if (ui.yearValue) ui.yearValue.textContent = state.year ?? "toutes";
    if (ui.allYears) ui.allYears.disabled = state.year === null;
    const shown = snapshot(list, state.year, state.person, state.filiations ? links : []);
    if (ui.filiations) ui.filiations.checked = state.filiations;
    places = new Map(shown.places.map((entry) => [entry.place.id, entry]));
    view.render(shown, state.year);
    // Un lieu sélectionné absent de ce qui est montré est oublié.
    if (state.place !== null && !places.has(state.place)) state = { ...state, place: null };
    history.replaceState(state, "", pageUrl(state));
    showSelection(false);
    setStatus(statusText(shown));
  }

  /** Charge et dessine la carte de l'état courant ; annule un chargement en cours. */
  async function load() {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement des migrations…");
    try {
      const data = await getJSON(
        config.api,
        current.person === null
          ? {}
          : {
              personne: current.person,
              branche: current.branch,
              generations: current.generations ?? config.allGenerations,
              profondeur: true,
            },
        { signal },
      );
      list = journeys(placesWithEvents(data), new Date().getFullYear());
      summary = data.summary;
      links = births(list, data.filiations);
      showHeader(data);
      view.frame(snapshot(list, null).places);
      draw();
    } catch (error) {
      if (error.name === "AbortError") return;
      list = [];
      places = new Map();
      if (ui.timebar) ui.timebar.hidden = true;
      view.render({ places: [], moves: [], births: [] }, null);
      showSelection(false);
      showHeader(null);
      setStatus(error instanceof ApiError ? error.message : "Les migrations n'ont pas pu être affichées.", true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  // Précédent et suivant du navigateur.
  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { place: null, year: null, filiations: true, ...event.state };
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
    labelDepth(ui.generations, ui.generationsValue, "toutes");
  });
  ui.generations?.addEventListener("change", () => {
    navigate({ ...state, generations: depthSetting(ui.generations), place: null });
  });
  ui.whole?.querySelector("button")?.addEventListener("click", () => {
    navigate({ ...state, person: null, place: null });
  });
  ui.fit?.addEventListener("click", () => view.fit());
  ui.zoomIn?.addEventListener("click", () => view.zoomIn());
  ui.zoomOut?.addEventListener("click", () => view.zoomOut());

  ui.year?.addEventListener("input", () => {
    state = { ...state, year: integer(ui.year.value) };
    draw();
  });
  ui.filiations?.addEventListener("change", () => {
    state = { ...state, filiations: ui.filiations.checked };
    draw();
  });
  ui.allYears?.addEventListener("click", () => {
    state = { ...state, year: null };
    draw();
  });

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
  load();
}
