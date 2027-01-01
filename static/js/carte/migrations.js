// Migrations (#19) : point d'entrée de la page.
//
// Elle lit la même API que la carte des lieux (GET /api/v1/carte) et en tire les
// parcours des personnes (journeys.js). Sans année, tous les trajets ; avec une année
// (?annee=), les trajets faits jusque-là et la répartition de la famille alors. Changer
// d'année ne recharge rien. L'adresse suit comme sur la carte des lieux.

import { getJSON } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import {
  createLoader,
  createStore,
  focusAfterChoice,
  forEachMount,
  integer,
  onEscape,
  plural,
  readConfig,
  roles,
  showSearchOrClear,
  statusWriter,
} from "../shared/display.js";
import { setUpSearch } from "../shared/search.js";
import { births, journeys, snapshot, yearRange } from "./journeys.js";
import { bindLineage, createLineageHeader, lineageQuery, lineageUi, lineageUrl, readLineage } from "./lineage.js";
import { createView } from "./migrations-view.js";
import { createPanel } from "./panel.js";
import { placesWithEvents } from "./places.js";

forEachMount("carte", start);

function start(mount) {
  const config = { ...readConfig(mount), tiles: mount.dataset.tiles };
  const { role, button } = roles(mount);
  const ui = {
    ...lineageUi(role),
    controls: role("controls"),
    status: role("status"),
    tilesStatus: role("tiles-status"),
    map: role("map"),
    help: role("help"),
    toggle: role("toggle"),
    box: role("box"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
    timebar: role("timebar"),
    year: role("year"),
    yearValue: role("year-value"),
    allYears: button("all-years"),
    filiations: role("filiations"),
  };
  if (!ui.map) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  ui.controls?.removeAttribute("hidden");
  ui.map.removeAttribute("hidden");
  ui.help?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());
  const setStatus = statusWriter(ui.status, () => openBox(true));
  const loader = createLoader(mount, setStatus);
  const header = createLineageHeader(mount, ui, "Migrations");

  const params = new URLSearchParams(location.search);
  const store = createStore(
    {
      ...readLineage(mount),
      place: integer(params.get("lieu")),
      year: integer(params.get("annee")),
      filiations: params.get("filiations") !== "non",
    },
    pageUrl,
  );
  let places = new Map();
  let list = [];
  let summary = null;
  let links = [];

  const view = createView(ui.map, {
    tiles: config.tiles,
    minimap: role("minimap"),
    onSelect: (placeId) => select(placeId, { focus: true }),
    onBackground: () => select(null),
    onTilesError: () => {
      if (!ui.tilesStatus) return;
      ui.tilesStatus.hidden = false;
      openBox(true);
    },
  });

  const panel = createPanel(role, config, {
    onCenter: (person) => navigate({ person: person.id, place: null }),
    onClose: () => select(null),
  });

  function pageUrl(next) {
    return lineageUrl(config, next, (query) => {
      if (next.year !== null) query.set("annee", next.year);
      if (!next.filiations) query.set("filiations", "non");
      if (next.place !== null) query.set("lieu", next.place);
    });
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(changes) {
    store.push(changes);
    load();
  }

  /** Sélectionne un lieu (null : ferme le panneau), sans nouvelle entrée d'historique. */
  function select(placeId, { focus = false } = {}) {
    store.replace({ place: placeId });
    showSelection(focus);
  }

  function showSelection(focus) {
    const entry = store.state.place !== null ? places.get(store.state.place) : null;
    view.select(entry ? store.state.place : null);
    if (entry) {
      panel?.show(entry, { focus });
    } else {
      panel?.hide();
    }
  }

  function statusText({ people, moveCount, undated }) {
    let text =
      store.state.year === null
        ? `${plural(people, "personne")}, ${plural(moveCount, "déplacement")}.`
        : `En ${store.state.year} : ${plural(people, "personne")} sur la carte, ${plural(moveCount, "déplacement")} depuis le début.`;
    if (store.state.year !== null && undated) {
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
    let { year } = store.state;
    year = year !== null && range ? Math.min(Math.max(year, range.min), range.max) : null;
    store.set({ year });
    if (ui.timebar) ui.timebar.hidden = !range;
    if (ui.year && range) {
      ui.year.min = range.min;
      ui.year.max = range.max;
      ui.year.value = year ?? range.max;
    }
    if (ui.yearValue) ui.yearValue.textContent = year ?? "toutes";
    if (ui.allYears) ui.allYears.disabled = year === null;
    const { filiations, person, place } = store.state;
    const shown = snapshot(list, year, person, filiations ? links : []);
    if (ui.filiations) ui.filiations.checked = filiations;
    places = new Map(shown.places.map((entry) => [entry.place.id, entry]));
    view.render(shown, year);
    // Un lieu sélectionné absent de ce qui est montré est oublié.
    if (place !== null && !places.has(place)) store.set({ place: null });
    store.replace();
    showSelection(false);
    setStatus(statusText(shown));
  }

  /** Charge et dessine la carte de l'état courant ; annule un chargement en cours. */
  function load() {
    const current = store.state;
    showSearchOrClear(ui, current.person);
    loader.run({
      loading: "Chargement des migrations…",
      failure: "Les migrations n'ont pas pu être affichées.",
      onError: () => {
        list = [];
        places = new Map();
        if (ui.timebar) ui.timebar.hidden = true;
        view.render({ places: [], moves: [], births: [] }, null);
        showSelection(false);
        header.show(null, store.state);
      },
      work: async (signal) => {
        const data = await getJSON(config.api, lineageQuery(config, current), { signal });
        list = journeys(placesWithEvents(data), new Date().getFullYear());
        summary = data.summary;
        links = births(list, data.filiations);
        header.show(data, store.state);
        view.frame(snapshot(list, null).places);
        draw();
      },
    });
  }

  store.onBack({ place: null, year: null, filiations: true }, () => load());

  onEscape(mount, {
    searchForm: ui.searchForm,
    isOpen: () => store.state.place !== null,
    close: () => select(null),
  });

  bindLineage(ui, (changes) => navigate({ ...changes, place: null }), openBox);

  ui.year?.addEventListener("input", () => {
    store.set({ year: integer(ui.year.value) });
    draw();
  });
  ui.filiations?.addEventListener("change", () => {
    store.set({ filiations: ui.filiations.checked });
    draw();
  });
  ui.allYears?.addEventListener("click", () => {
    store.set({ year: null });
    draw();
  });

  setUpSearch(config, ui, (person) => {
    header.remember(person);
    openBox(false);
    navigate({ person: person.id, place: null });
    focusAfterChoice(ui);
  });

  store.start();
  load();
}
