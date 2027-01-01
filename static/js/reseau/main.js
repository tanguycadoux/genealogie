// Graphe en réseau des personnes (#42) : point d'entrée du module.
//
// Le module ne parle qu'à l'API (GET /api/v1/reseau, /api/v1/personnes pour la
// recherche, PUT et DELETE /api/v1/reseau/positions pour la disposition). La page lui fournit un point de montage, l'élément [data-reseau], dont les
// attributs data-* donnent les URL et la personne de départ (voir
// apps/core/templates/core/network.html et docs/architecture.md). Les éléments
// [data-role] qu'il contient (titre, commandes, zone du graphe, panneau…) sont
// facultatifs.
//
// Ergonomie : un clic (ou Entrée) sur une personne la sélectionne : le panneau latéral
// montre son résumé et ses proches, et son réseau proche est mis en évidence (le reste
// est atténué). Depuis le panneau : « Centrer le réseau ici » (ou double-clic sur la
// personne), « Ouvrir la fiche » et « Lien de parenté ». Échap, le bouton « Fermer » ou un clic
// sur le fond ferment le panneau. L'adresse de la page suit (history) : la personne centrale et les
// degrés (une entrée d'historique par recentrage), la sélection (?selection=, sans
// nouvelle entrée).
//
// Chemin de parenté (#65) : l'outil (shared/kinship.js) choisit deux personnes, dans la
// recherche ou depuis le panneau. Le chemin est mis en évidence, les personnes qui
// manquent au réseau affiché sont ajoutées (sans enregistrer leur place), et les deux
// personnes sont dans l'adresse (?de=, ?a=).
//
// Disposition (#53) : un seul plan pour tous les réseaux, l'année en cours au centre et
// chacun autour, selon son année de naissance. Les positions sont enregistrées en base
// quand le graphe est au repos, pour le retrouver identique ; « Réinitialiser la
// disposition » efface tout.

import { getJSON, urlFor } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import { bindDepthSlider, showDepthSlider, shownDepth } from "../shared/depth.js";
import {
  createLoader,
  createStore,
  focusAfterChoice,
  forEachMount,
  integer,
  onEscape,
  readConfig,
  roles,
  showSearchOrClear,
  showSubject,
  statusWriter,
  titleWriter,
  withQuery,
} from "../shared/display.js";
import { readKinship, writeKinship } from "../shared/kinship.js";
import { createPanel } from "../shared/panel.js";
import { setUpSearch } from "../shared/search.js";
import { createSelection } from "../shared/selection.js";
import { relativesFill, scopeSetting } from "./details.js";
import { buildGraph, familyIndex, neighborhood, pathNodes, relatives, withPath } from "./graph.js";
import { createSaver } from "./positions.js";
import { createView } from "./view.js";

forEachMount("reseau", start);

function start(mount) {
  const config = {
    ...readConfig(mount),
    positions: mount.dataset.positions,
    positionsLimit: integer(mount.dataset.positionsLimit),
    csrf: mount.dataset.csrf,
    allDegrees: integer(mount.dataset.allDegrees),
  };
  const { role, button } = roles(mount);
  const ui = {
    title: role("title"),
    dates: role("dates"),
    box: role("box"),
    clear: role("clear"),
    toggle: role("toggle"),
    toggleName: role("toggle-name"),
    controls: role("controls"),
    status: role("status"),
    graph: role("graph"),
    tooltip: role("tooltip"),
    help: role("help"),
    panel: role("panel"),
    degrees: role("degrees"),
    degreesValue: role("degrees-value"),
    reset: button("reset"),
    saveStatus: role("save-status"),
    kinshipOpen: button("kinship-open"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  for (const element of [ui.controls, ui.graph, ui.help]) element?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());
  const setStatus = statusWriter(ui.status, () => openBox(true));
  const setTitle = titleWriter();
  const loader = createLoader(mount, setStatus);

  // État affiché : la personne centrale (null : réseau entier), les degrés choisis
  // (null : tous) et la personne sélectionnée (null : aucune).
  const store = createStore(
    {
      person: integer(mount.dataset.person),
      degrees: integer(mount.dataset.degrees),
      selection: integer(new URLSearchParams(location.search).get("selection")),
      ...readKinship(location.search),
    },
    pageUrl,
  );
  // Données du réseau affiché : la réponse de l'API, et l'index de la famille, chemin de
  // parenté compris.
  let network = null;
  let family = null;
  // Vrai si le graphe affiché contient des personnes ajoutées pour un chemin.
  let extended = false;

  const center = (person) => {
    if (person.id === store.state.person) return;
    navigate({ person: person.id });
  };

  // Enregistrement de la disposition : sans URL (page d'un autre gabarit), rien.
  const saver = config.positions
    ? createSaver(config, {
        isBusy: () => view.isDragging(),
        onError: (message) => setSaveStatus(message),
        onSaved: () => setSaveStatus(""),
      })
    : null;

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    panel: ui.panel,
    controls: ui.box,
    minimap: role("minimap"),
    panelId: ui.panel?.id,
    onSelect: (person, { add }) => selection.choose(person, add),
    onCenter: center,
    onBackground: () => selection.background(),
    onSettle: (nodes) => saver?.settle(nodes),
  });

  const scope = scopeSetting(role, () => selection.show());
  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => selection.clear({ focus: true }),
    onKinship: (person) => selection.pick(person),
    fill: relativesFill(role, (person) => selection.choose(person, false)),
  });

  // Un chemin de parenté affiché l'emporte sur le réseau proche de la sélection.
  const showsPath = () => Boolean(selection.kinship?.result()?.chain.length);

  const selection = createSelection(role, config, store, {
    panel,
    entry: (id) => family?.persons.get(id),
    mark: (person) => {
      view.select(person?.id ?? null);
      if (!showsPath()) view.highlight(person ? neighborhood(family, person.id, scope()) : null);
    },
    details: (person) => [
      person,
      {
        relatives: relatives(family, person.id),
        expandable: person.expandable,
        central: person.id === network.root,
      },
    ],
    // La carte, posée sur le graphe, ne doit pas cacher la personne.
    settle: (person) => person && view.keepVisible(person.id),
    focusPerson: (id) => view.focusNode(id),
    onPath: () => showKinship(),
    // Un nom du chemin : le graphe le désigne, la carte reste sur la première personne.
    onPathName: (person) => view.focusNode(person.id),
  });
  const { kinship } = selection;

  function setSaveStatus(text) {
    if (text) openBox(true);
    if (ui.saveStatus) ui.saveStatus.textContent = text;
  }

  function pageUrl({ person, degrees, selection: selected, de, a }) {
    const url = person === null ? config.wholeUrl : urlFor(config.pageUrl, person);
    const params = new URLSearchParams();
    if (person !== null && degrees !== null) params.set("degres", degrees);
    if (selected !== null) params.set("selection", selected);
    writeKinship(params, { de, a });
    return withQuery(url, params);
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(changes) {
    store.push(changes);
    load();
  }

  /**
   * Dessine le chemin de parenté de l'outil sur le réseau chargé (ou le retire) : ajoute
   * les personnes qui manquent, puis met le chemin en évidence.
   */
  function showKinship() {
    if (!network) return;
    const path = kinship?.result();
    const found = Boolean(path?.chain.length);
    const shown = found ? withPath(network, path) : { network, added: 0 };
    // Le graphe n'est redessiné que si des personnes arrivent ou repartent.
    if (shown.network !== network || extended) {
      extended = shown.network !== network;
      family = familyIndex(shown.network);
      view.render(buildGraph(shown.network, view.positions()), { keep: true });
    }
    if (found) selection.reveal();
    const nodes = found ? pathNodes(path) : { ids: null };
    view.showPath(nodes.ids, nodes.around);
    selection.selectFirst();
    if (store.state.selection !== null && !family.persons.has(store.state.selection)) {
      store.replace({ selection: null });
    }
    selection.show();
    let text = statusText();
    if (shown.added) {
      const s = shown.added > 1 ? "s" : "";
      text += ` ${shown.added} personne${s} ajoutée${s} pour montrer le chemin.`;
    }
    setStatus(text);
  }

  /** Met à jour l'en-tête et les commandes d'après le réseau reçu. */
  function showHeader() {
    const root = network.persons.find((person) => person.id === network.root) ?? null;
    showSubject(ui, root?.display_name ?? "Réseau entier", root);
    setTitle(root ? `Réseau · ${root.display_name}` : "Réseau entier");
    if (ui.degrees) {
      if (root) {
        showDepthSlider(ui.degrees, ui.degreesValue, {
          setting: store.state.degrees,
          known: network.depth,
          all: "tous",
        });
      } else {
        ui.degrees.disabled = true;
        if (ui.degreesValue) ui.degreesValue.textContent = "–";
      }
    }
  }

  function statusText() {
    const count = network.persons.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    if (network.truncated) {
      const which =
        network.root === null ? "les premières saisies" : "les plus proches de la personne centrale";
      return `Réseau tronqué : seules ${people} sont affichées (${which}), la limite étant atteinte.`;
    }
    if (network.root === null) return `Réseau entier : ${people}.`;
    const shown = shownDepth(network.degrees, network.depth);
    const degrees = `${shown} degré${shown > 1 ? "s" : ""}`;
    return `${people} à ${degrees} au plus.`;
  }

  /**
   * Charge et dessine le réseau de l'état courant ; annule un chargement en cours.
   * `fresh` : ne pas repartir des positions affichées (après une réinitialisation).
   */
  function load({ fresh = false } = {}) {
    const current = store.state;
    showSearchOrClear(ui, current.person);
    loader.run({
      loading: "Chargement du réseau…",
      failure: "Le graphe n'a pas pu être affiché.",
      work: async (signal) => {
        network = await getJSON(
          config.api,
          current.person === null
            ? {}
            : {
                personne: current.person,
                degres: current.degrees ?? config.allDegrees,
                profondeur: true,
              },
          { signal },
        );
        family = familyIndex(network);
        showHeader();
        view.render(buildGraph(network, fresh ? new Map() : view.positions()));
        extended = false;
        // Le chemin de parenté reprend sa place ; une sélection hors du graphe est oubliée.
        showKinship();
      },
    });
  }

  // La sélection et le chemin suivent l'entrée d'historique.
  store.onBack({ selection: null, de: null, a: null }, () => {
    // L'ancien graphe est oublié d'abord : le lien de parenté restauré ne doit pas y
    // chercher la personne sélectionnée.
    network = null;
    selection.restore();
    load();
  });

  onEscape(mount, {
    searchForm: ui.searchForm,
    kinship: selection.element(),
    isOpen: selection.isOpen,
    close: () => selection.clear({ focus: true }),
  });

  // Degrés : le graphe change quand on lâche le curseur.
  bindDepthSlider(ui.degrees, ui.degreesValue, "tous", (degrees) => {
    if (store.state.person !== null) navigate({ degrees });
  });

  ui.kinshipOpen?.addEventListener("click", () => {
    openBox(false);
    if (!kinship || kinship.isOpen()) return;
    const selected = store.state.selection;
    // L'outil s'ouvre dans la carte : avec la personne sélectionnée en premier, s'il y en a une.
    selection.open(selected !== null ? family?.persons.get(selected) : null);
  });

  if (saver) {
    ui.reset?.addEventListener("click", async () => {
      const ok = window.confirm(
        "Réinitialiser la disposition ? Toutes les positions enregistrées seront effacées, " +
          "pour tous les réseaux.",
      );
      if (!ok) return;
      try {
        await saver.reset();
        load({ fresh: true });
      } catch {
        // Message déjà affiché (onError) ; le graphe reste tel quel.
      }
    });
    // La page se ferme ou passe en arrière-plan : ce qui attend part tout de suite.
    window.addEventListener("pagehide", () => saver.flush({ keepalive: true }));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") saver.flush({ keepalive: true });
    });
  } else {
    role("reset")?.setAttribute("hidden", "");
  }

  setUpSearch(config, ui, (person) => {
    openBox(false);
    navigate({ person: person.id, selection: null });
    focusAfterChoice(ui);
  });

  // La croix : une vue vierge, où la recherche revient. Précédent retrouve la personne.
  ui.clear?.querySelector("button")?.addEventListener("click", () => {
    // La nouvelle entrée d'abord : fermer l'outil réécrit l'entrée courante.
    navigate({ person: null, selection: null, de: null, a: null });
    kinship?.close();
    openBox(true);
    ui.searchInput?.focus();
  });

  store.start();
  kinship?.set({ de: store.state.de, a: store.state.a });
  load();
}
