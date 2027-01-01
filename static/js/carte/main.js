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
  reportError,
  roles,
  showSearchOrClear,
  statusWriter,
} from "../shared/display.js";
import { createKinshipTool, readKinship, restoreKinship, writeKinship } from "../shared/kinship.js";
import { setUpSearch } from "../shared/search.js";
import { bindLineage, createLineageHeader, lineageQuery, lineageUi, lineageUrl, readLineage } from "./lineage.js";
import { createPanel } from "./panel.js";
import { placesOfPersons, placesWithEvents } from "./places.js";
import { createView } from "./view.js";

forEachMount("carte", start);

function start(mount) {
  const config = {
    ...readConfig(mount),
    tiles: mount.dataset.tiles,
    pathEventLimit: integer(mount.dataset.pathEventLimit),
  };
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
    kinshipOpen: button("kinship-open"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.map) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  ui.controls?.removeAttribute("hidden");
  ui.map.removeAttribute("hidden");
  ui.help?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());
  const setStatus = statusWriter(ui.status, () => openBox(true));
  const loader = createLoader(mount, setStatus);
  const header = createLineageHeader(mount, ui, "Carte");

  const store = createStore(
    {
      ...readLineage(mount),
      place: integer(new URLSearchParams(location.search).get("lieu")),
      ...readKinship(location.search),
    },
    pageUrl,
  );
  let places = new Map();
  // La lignée chargée : ses lieux et son décompte, montrés sans lien de parenté.
  let base = { list: [], status: "" };
  // Tous les événements de la base, chargés au premier chemin de parenté (une promesse),
  // puis gardés ; null tant qu'ils n'ont pas été demandés.
  let everything = null;
  let everythingData = null;
  // Vrai quand la carte montre les lieux d'un chemin.
  let onPath = false;

  const view = createView(ui.map, {
    tiles: config.tiles,
    minimap: role("minimap"),
    onSelect: (placeId) => select(placeId, { focus: true }),
    // Un clic dans le vide efface tout : le lieu et le lien de parenté. Sauf quand l'outil
    // attend une personne : le clic l'a seulement manquée.
    onBackground: () => {
      if (!kinship?.isAiming()) clear();
    },
    onTilesError: () => {
      if (!ui.tilesStatus) return;
      ui.tilesStatus.hidden = false;
      openBox(true);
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
      store.replace(people);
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
        if (store.state.place !== null) showSelection(false);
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
    // La nouvelle entrée d'abord : fermer l'outil réécrit l'entrée courante, et « Précédent »
    // doit retrouver le lien.
    store.push({ ...changes, place: null, de: null, a: null });
    load();
    kinship?.close();
  }

  function pageUrl(next) {
    return lineageUrl(config, next, (params) => {
      if (next.place !== null) params.set("lieu", next.place);
      writeKinship(params, next);
    });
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
      view.keepVisible(store.state.place, role("panel"));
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
    if (store.state.place !== null && !places.has(store.state.place) && !waiting) {
      store.replace({ place: null });
    }
    showSelection(false);
    view.render(list, role("panel"));
    view.select(places.has(store.state.place) ? store.state.place : null);
    setStatus(ids ? pathStatus(ids, list) : base.status);
  }

  async function loadEverything() {
    everything ??= getJSON(config.api, { limite: config.pathEventLimit });
    setStatus("Chargement des lieux du chemin…");
    try {
      everythingData = await everything;
      draw();
    } catch (error) {
      everything = null;
      reportError(setStatus, error, "Les lieux du chemin n'ont pas pu être affichés.");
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
  function load() {
    const current = store.state;
    showSearchOrClear(ui, current.person);
    return loader.run({
      loading: "Chargement de la carte…",
      failure: "La carte n'a pas pu être affichée.",
      onError: () => {
        places = new Map();
        base = { list: [], status: "" };
        onPath = false;
        view.render([]);
        showSelection(false);
        header.show(null, store.state);
      },
      work: async (signal) => {
        const data = await getJSON(config.api, lineageQuery(config, current), { signal });
        const list = placesWithEvents(data);
        base = { list, status: statusText(data, list.length) };
        header.show(data, store.state);
        // Un chemin de parenté déjà trouvé reste affiché.
        show(everythingData ? pathIds() : null);
        // Sinon les événements de toute la base restent à charger.
        if (!everythingData) draw();
      },
    });
  }

  // Le lien de parenté suit l'entrée d'historique.
  store.onBack({ place: null, de: null, a: null }, (state) => {
    // La carte d'un chemin est oubliée d'abord : la fermer ne doit pas y chercher le lieu.
    onPath = false;
    restoreKinship(kinship, state);
    load();
  });

  onEscape(mount, {
    searchForm: ui.searchForm,
    kinship: role("kinship"),
    isOpen: () => store.state.place !== null || Boolean(kinship?.isOpen()),
    close: () => clear(),
  });

  bindLineage(ui, explore, openBox);

  ui.kinshipOpen?.addEventListener("click", () => {
    if (!kinship) return;
    openBox(false);
    if (kinship.isOpen()) return;
    panel?.showBlank();
    kinship.open();
  });

  setUpSearch(config, ui, (person) => {
    header.remember(person);
    openBox(false);
    explore({ person: person.id });
    focusAfterChoice(ui);
  });

  store.start();
  kinship?.set({ de: store.state.de, a: store.state.a });
  showSelection(false);
  load().then(() => {
    // Lien partagé avec ?lieu= : le marqueur est sorti de son groupe.
    if (store.state.place !== null) view.reveal(store.state.place);
  });
}
