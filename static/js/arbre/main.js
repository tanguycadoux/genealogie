// Arbre classique (#16) et éventail des ancêtres (#69), deux vues de la même page : point
// d'entrée du module. La vue est dans l'adresse (?vue=eventail) ; en changer garde la
// personne centrale, la sélection et le lien de parenté.
//
// Le module ne parle qu'à l'API (GET /api/v1/arbre/{id}, et /api/v1/personnes pour la
// recherche). La page lui fournit un point de montage, l'élément [data-arbre], dont les
// attributs data-* donnent les URL, la personne centrale et les réglages (voir
// apps/core/templates/core/tree.html et docs/architecture.md). Les éléments [data-role]
// qu'il contient (titre, commandes, zone de l'arbre, panneau…) sont facultatifs.
//
// Ergonomie : un clic (ou Entrée) sur une personne la sélectionne : le panneau montre
// son résumé, avec « Centrer l'arbre ici » (ou double-clic sur la carte), « Ouvrir la
// fiche » et « Réseau ». Échap, le bouton « Fermer » ou un clic sur le fond ferment le
// panneau. L'adresse de la page suit (history) : la personne centrale et les réglages
// (une entrée d'historique par changement), la sélection (?selection=, sans nouvelle
// entrée).
//
// Chemin de parenté (#66) : l'outil (shared/kinship.js), dans le panneau, choisit deux
// personnes comme sur le réseau : un clic pour la première, Ctrl+clic pour la seconde,
// un clic sur le fond ferme tout. Le chemin est mis en évidence sur l'arbre affiché ; les
// personnes qu'il ne contient pas n'y sont pas ajoutées : le panneau les nomme, déplie le
// chemin complet et propose de l'ouvrir sur le réseau. Les deux personnes sont dans
// l'adresse (?de=, ?a=).
//
// Les positions sont calculées (layout.js) à chaque chargement : rien n'est enregistré.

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
import { placeLines } from "./details.js";
import { layoutFan } from "./fan-layout.js";
import { createFanView } from "./fan-view.js";
import { layoutTree } from "./layout.js";
import { treePath } from "./path.js";
import { createView } from "./view.js";

const FAN = "eventail";
// Rayon de l'éventail selon l'année de naissance (sinon selon la génération).
const BY_BIRTH = "naissance";

forEachMount("arbre", start);

function start(mount) {
  const config = readConfig(mount);
  const { role, button, link } = roles(mount);
  const ui = {
    title: role("title"),
    dates: role("dates"),
    controls: role("controls"),
    toggle: role("toggle"),
    toggleName: role("toggle-name"),
    box: role("box"),
    clear: role("clear"),
    status: role("status"),
    graph: role("graph"),
    tooltip: role("tooltip"),
    help: role("help"),
    panel: role("panel"),
    ancestors: role("ancestors"),
    ancestorsValue: role("ancestors-value"),
    descendants: role("descendants"),
    descendantsValue: role("descendants-value"),
    siblings: role("siblings"),
    root: button("root"),
    radius: role("radius"),
    generations: role("generations"),
    generationsValue: role("generations-value"),
    kinshipOpen: button("kinship-open"),
    missing: role("kinship-missing"),
    missingText: role("kinship-missing-text"),
    missingLink: link("kinship-network"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  ui.controls?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());
  const setStatus = statusWriter(ui.status, () => openBox(true));
  const setTitle = titleWriter();
  const loader = createLoader(mount, setStatus);

  // État affiché : la personne centrale (null : aucune, il faut en choisir une), les
  // générations d'ascendants et de descendants (null : toutes), la fratrie, la vue et
  // la personne sélectionnée.
  const store = createStore(
    {
      person: integer(mount.dataset.person),
      ancestors: integer(mount.dataset.ancestors),
      descendants: integer(mount.dataset.descendants),
      siblings: mount.dataset.siblings !== "non",
      view: mount.dataset.view === FAN ? FAN : "arbre",
      generations: integer(mount.dataset.generations),
      radius: mount.dataset.radius === BY_BIRTH ? BY_BIRTH : "generation",
      selection: integer(new URLSearchParams(location.search).get("selection")),
      ...readKinship(location.search),
    },
    pageUrl,
    { onWrite: () => updateViewLinks() },
  );
  // Données de l'arbre affiché : la réponse de l'API et sa disposition.
  let tree = null;
  let layout = null;

  const center = (person) => {
    if (person.id === store.state.person) return;
    navigate({ person: person.id, selection: null });
  };

  const callbacks = {
    tooltip: ui.tooltip,
    panelId: ui.panel?.id,
    panel: ui.panel,
    controls: ui.box,
    minimap: role("minimap"),
    onSelect: (person, { add }) => selection.choose(person, add),
    onCenter: center,
    onBackground: () => selection.background(),
  };
  // La vue dessinée (arbre ou éventail) : créée au premier chargement, remplacée quand on
  // change de vue.
  let view = null;
  let viewKind = null;

  function useView(kind) {
    if (kind === viewKind) return;
    view?.destroy();
    view = (kind === FAN ? createFanView : createView)(ui.graph, callbacks);
    viewKind = kind;
  }

  /** Montre les réglages, la légende et l'aide de la vue courante. */
  function showViewParts() {
    for (const part of mount.querySelectorAll("[data-view-only]")) {
      part.hidden = part.dataset.viewOnly !== store.state.view;
    }
    for (const input of ui.radius?.querySelectorAll("input") ?? []) {
      input.checked = input.value === store.state.radius;
    }
  }

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => selection.clear({ focus: true }),
    onKinship: (person) => selection.pick(person),
    place: placeLines,
  });

  /** « cet arbre » ou « cet éventail », pour les messages. */
  function drawing() {
    return store.state.view === FAN ? "cet éventail" : "cet arbre";
  }

  /** La (première) carte d'une personne de l'arbre affiché ; undefined si elle n'y est pas. */
  function card(personId) {
    return layout?.cards.find((item) => item.person.id === personId);
  }

  const selection = createSelection(role, config, store, {
    panel,
    entry: card,
    mark: (found) => view?.select(found ? found.person.id : null),
    details: ({ person, places, others }) => [
      person,
      { central: person.id === tree.root, places, others },
    ],
    // Le panneau, posé sur le dessin, ne doit pas cacher la personne.
    settle: (found) => view?.frame(found ? found.person.id : null),
    first: (id) => Boolean(card(id)),
    focusPerson: (id) => view?.focusPerson(id),
    onPath: () => showKinship(),
    // Un nom du chemin : l'arbre le désigne, s'il y est.
    onPathName: (person) => {
      if (card(person.id)) view?.focusPerson(person.id);
      else setStatus(`${person.display_name} n'est pas dans ${drawing()}.`, false, { show: true });
    },
    // Au bas de la carte : ce que l'arbre ne montre pas du chemin, sinon l'outil.
    revealed: () => (ui.missing && !ui.missing.hidden ? ui.missing : role("kinship")),
  });
  const { kinship } = selection;

  function pageUrl(next) {
    const { person, ancestors, descendants, siblings, selection: selected, de, a } = next;
    if (person === null) {
      return next.view === FAN ? `${config.emptyUrl}?vue=${FAN}` : config.emptyUrl;
    }
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!siblings) params.set("fratrie", "non");
    if (next.view === FAN) params.set("vue", FAN);
    if (next.generations !== null) params.set("generations", next.generations);
    if (next.radius === BY_BIRTH) params.set("rayon", BY_BIRTH);
    if (selected !== null) params.set("selection", selected);
    writeKinship(params, { de, a });
    return withQuery(urlFor(config.pageUrl, person), params);
  }

  // Le menu « Arbre » de l'en-tête : ses liens suivent l'état de la page, et changent de
  // vue sans la recharger (personne centrale, sélection et lien de parenté gardés).
  const viewLinks = document.querySelectorAll("a[data-tree-view]");

  function updateViewLinks() {
    for (const link of viewLinks) {
      const view = link.dataset.treeView;
      link.href = pageUrl({ ...store.state, view });
      link.toggleAttribute("data-active", view === store.state.view);
      // « Page courante » seulement sans personne, comme les autres liens de l'en-tête.
      if (view === store.state.view && store.state.person === null) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
  }

  for (const link of viewLinks) {
    link.addEventListener("click", (event) => {
      // Ctrl, Cmd ou Maj : le lien s'ouvre ailleurs, comme d'ordinaire.
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      link.closest("details")?.removeAttribute("open");
      const view = link.dataset.treeView;
      if (view === store.state.view) return;
      if (store.state.person !== null) navigate({ view });
      else {
        store.replace({ view });
        showViewParts();
      }
    });
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(changes) {
    store.push(changes);
    load();
  }

  /** Met en évidence le chemin de parenté de l'outil sur l'arbre affiché (ou le retire). */
  function showKinship() {
    if (!layout) return;
    const result = kinship?.result();
    const path = result?.chain.length ? treePath(result, layout) : null;
    selection.selectFirst();
    // Une sélection hors de l'arbre affiché est oubliée.
    if (store.state.selection !== null && !card(store.state.selection)) {
      store.set({ selection: null });
    }
    store.replace();
    // Le panneau d'abord : il réduit la zone de l'arbre, sur laquelle le zoom se règle.
    selection.show();
    showMissing(result, path);
    view?.showPath(path);
    const outside = path && (path.missing.length || path.cut);
    setStatus(`${statusText()}${outside ? ` Le chemin de parenté sort de ${drawing()}.` : ""}`);
    if (path) selection.reveal();
  }

  /**
   * Ce que l'arbre ne montre pas du chemin : le signale dans le panneau, déplie le chemin
   * complet et propose de l'ouvrir sur le réseau.
   */
  function showMissing(result, path) {
    if (!ui.missing) return;
    const outside = Boolean(path && (path.missing.length || path.cut));
    ui.missing.hidden = !outside;
    if (!outside) return;
    const names = path.missing.map((person) => person.display_name).join(", ");
    ui.missingText.textContent = names
      ? `Hors de ${drawing()} : ${names}.`
      : `Une partie du chemin n'est pas tracée sur ${drawing()}.`;
    const details = role("kinship-path");
    if (details) details.open = true;
    if (ui.missingLink && config.networkUrl) {
      const params = new URLSearchParams({ selection: result.person });
      writeKinship(params, { de: result.person, a: result.other });
      ui.missingLink.href = `${urlFor(config.networkUrl, result.person)}?${params}`;
    }
  }

  /** Met à jour l'en-tête et les réglages d'après l'arbre reçu (ou son absence). */
  function showHeader() {
    const root = tree?.persons.find((person) => person.id === tree.root) ?? null;
    showSubject(ui, root?.display_name ?? "Arbre", root);
    setTitle(root ? `Arbre · ${root.display_name}` : "Arbre");
    const fan = store.state.view === FAN;
    if (ui.generations && fan) {
      const depth = Math.max(layout?.depth ?? 1, 1);
      ui.generations.max = depth;
      ui.generations.value = Math.max(layout?.shown ?? depth, 1);
      ui.generations.disabled = !root;
      showGenerations();
    }
    for (const [input, output, key] of [
      [ui.ancestors, ui.ancestorsValue, "ancestors"],
      [ui.descendants, ui.descendantsValue, "descendants"],
    ]) {
      // L'éventail ne donne pas la profondeur : ses données ne règlent pas ces curseurs.
      if (!input || fan) continue;
      if (tree) {
        showDepthSlider(input, output, { setting: store.state[key], known: tree.depth[key], all: "tous" });
      }
    }
    if (ui.siblings) ui.siblings.checked = store.state.siblings;
    for (const button of [ui.root, ui.kinshipOpen]) if (button) button.disabled = !root;
  }

  /** « 4 », ou « toutes (6) » quand le curseur est au bout. */
  function showGenerations() {
    const { value, max } = ui.generations;
    if (ui.generationsValue) ui.generationsValue.textContent = value === max ? "toutes" : value;
  }

  function fanStatusText() {
    const ancestors = new Set(layout.cards.filter((c) => c.generation).map((c) => c.person.id)).size;
    const unknown = layout.unknown.length;
    const s = (count) => (count > 1 ? "s" : "");
    return (
      `${ancestors} ancêtre${s(ancestors)} sur ${layout.shown} génération${s(layout.shown)}` +
      `${layout.shown < layout.depth ? ` (${layout.depth} connues)` : ""}, ` +
      `${unknown} parent${s(unknown)} à trouver.`
    );
  }

  function statusText() {
    if (store.state.view === FAN) return fanStatusText();
    const count = tree.persons.length;
    const places = layout.cards.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    const repeated = places > count ? ` (${places} places : implexe)` : "";
    const generations = (count) => `${count} génération${count > 1 ? "s" : ""}`;
    return (
      `${people}${repeated} : ` +
      `ascendants sur ${generations(shownDepth(tree.ancestors, tree.depth.ancestors))}, ` +
      `descendants sur ${generations(shownDepth(tree.descendants, tree.depth.descendants))}.`
    );
  }

  /** Charge et dessine l'arbre de l'état courant ; annule un chargement en cours. */
  function load() {
    loader.abort();
    showViewParts();
    showSearchOrClear(ui, store.state.person);
    if (store.state.person === null) {
      tree = null;
      layout = null;
      ui.graph.hidden = true;
      if (ui.help) ui.help.hidden = true;
      panel?.hide();
      showHeader();
      setStatus("Choisissez une personne pour afficher son arbre.");
      // La recherche est le seul geste possible : la boîte est ouverte, même sur téléphone.
      openBox(true);
      ui.searchInput?.focus();
      return;
    }
    const current = store.state;
    loader.run({
      loading: "Chargement de l'arbre…",
      failure: "L'arbre n'a pas pu être affiché.",
      work: async (signal) => {
        const fan = current.view === FAN;
        tree = await getJSON(
          urlFor(config.api, current.person),
          fan
            ? { ascendants: config.allGenerations, descendants: 0, fratrie: false }
            : {
                ascendants: current.ancestors ?? config.allGenerations,
                descendants: current.descendants ?? config.allGenerations,
                fratrie: current.siblings,
                profondeur: true,
              },
          { signal },
        );
        layout = fan
          ? layoutFan(tree, {
              generations: current.generations,
              byBirth: current.radius === BY_BIRTH,
            })
          : layoutTree(tree);
        showHeader();
        // La zone doit être visible avant le dessin (mesure du texte des cartes).
        ui.graph.hidden = false;
        if (ui.help) ui.help.hidden = false;
        useView(current.view);
        // Un panneau resté de l'arbre précédent fausserait le cadrage.
        if (store.state.selection === null && !kinship?.isOpen()) panel?.hide();
        view.render(layout);
        // Le chemin de parenté reprend sa place sur le nouvel arbre.
        showKinship();
      },
    });
  }

  // La sélection et le chemin suivent l'entrée d'historique.
  const defaults = { view: "arbre", generations: null, radius: "generation", selection: null, de: null, a: null };
  store.onBack(defaults, () => {
    // L'ancien dessin est oublié d'abord : le lien de parenté restauré ne doit pas y
    // chercher la personne sélectionnée.
    layout = null;
    selection.restore();
    updateViewLinks();
    load();
  });

  onEscape(mount, {
    searchForm: ui.searchForm,
    kinship: selection.element(),
    isOpen: selection.isOpen,
    close: () => selection.clear({ focus: true }),
  });

  /** Un réglage de l'arbre : sans personne centrale, il est seulement retenu. */
  function setting(changes) {
    if (store.state.person === null) store.set(changes);
    else navigate(changes);
  }

  // Générations : l'arbre change quand on lâche le curseur.
  for (const [input, output, key] of [
    [ui.ancestors, ui.ancestorsValue, "ancestors"],
    [ui.descendants, ui.descendantsValue, "descendants"],
  ]) {
    bindDepthSlider(input, output, "tous", (value) => setting({ [key]: value }));
  }
  ui.siblings?.addEventListener("change", () => setting({ siblings: ui.siblings.checked }));
  ui.radius?.addEventListener("change", (event) => setting({ radius: event.target.value }));
  ui.generations?.addEventListener("input", showGenerations);
  ui.generations?.addEventListener("change", () => {
    const { value, max } = ui.generations;
    navigate({ generations: value === max ? null : integer(value) });
  });

  ui.root?.addEventListener("click", () => view?.focusRoot());
  ui.kinshipOpen?.addEventListener("click", () => {
    openBox(false);
    if (!kinship || kinship.isOpen()) return;
    const selected = store.state.selection;
    // L'outil s'ouvre dans le panneau : avec la personne sélectionnée en premier, s'il y en a une.
    selection.open(selected !== null ? card(selected)?.person : null);
  });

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
  updateViewLinks();
  showViewParts();
  kinship?.set({ de: store.state.de, a: store.state.a });
  load();
}
