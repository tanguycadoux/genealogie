// Frise verticale (#17), le temps de haut en bas : point d'entrée du module.
//
// Le module ne parle qu'à l'API (GET /api/v1/frise/{id}, et /api/v1/personnes pour la
// recherche). La page lui fournit un point de montage, l'élément [data-frise] (voir
// apps/core/templates/core/timeline.html et docs/architecture.md).
//
// Même ergonomie que l'arbre : un clic (ou Entrée) sélectionne et ouvre le panneau, un
// double-clic centre la frise sur la personne ; Échap, « Fermer » ou un clic sur le
// fond ferment. L'adresse suit : personne centrale et réglages (une entrée d'historique par
// changement), sélection (?selection=, sans nouvelle entrée). Le zoom n'y est pas.
// Rien n'est enregistré.
//
// Pleine page (#121) : les réglages sont dans une boîte posée sur la frise, repliée en un
// bouton sur petit écran (shared/box.js), avec le décompte et, sous « ? », la légende.
//
// Chemin de parenté (#67) : le même outil que sur le réseau (shared/kinship.js), dans la
// carte de la première personne (Ctrl+clic pour la seconde). Les barres et les traits du
// chemin sont mis en évidence ; les personnes hors de la frise n'y sont pas ajoutées : la
// carte les nomme et propose de voir le chemin sur le réseau. Les deux personnes sont dans
// l'adresse (?de=, ?a=).

import { getJSON, urlFor } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import { bindDepthSlider, showDepthSlider } from "../shared/depth.js";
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
import { eventLines, placeLines } from "./details.js";
import { layoutTimeline } from "./layout.js";
import { createView } from "./view.js";

forEachMount("frise", start);

function start(mount) {
  const config = readConfig(mount);
  const { role, button, link } = roles(mount);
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
    ancestors: role("ancestors"),
    ancestorsValue: role("ancestors-value"),
    descendants: role("descendants"),
    descendantsValue: role("descendants-value"),
    partners: role("partners"),
    period: role("period"),
    periodFrom: role("period-from"),
    periodTo: role("period-to"),
    root: button("root"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
    kinshipOpen: button("kinship-open"),
    missing: role("kinship-missing"),
    missingNames: role("kinship-missing-names"),
    missingLink: link("kinship-missing-link"),
  };
  if (!ui.graph || !ui.tooltip) return;

  ui.controls?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());
  const setStatus = statusWriter(ui.status, () => openBox(true));
  const setTitle = titleWriter();
  const loader = createLoader(mount, setStatus);

  const store = createStore(
    {
      person: integer(mount.dataset.person),
      ancestors: integer(mount.dataset.ancestors),
      descendants: integer(mount.dataset.descendants),
      partners: mount.dataset.partners !== "non",
      selection: integer(new URLSearchParams(location.search).get("selection")),
      ...readKinship(location.search),
    },
    pageUrl,
  );
  let data = null;
  let layout = null;

  const center = (person) => {
    if (person.id === store.state.person) return;
    navigate({ person: person.id, selection: null });
  };

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    panelId: role("panel")?.id,
    panel: role("panel"),
    controls: ui.controls,
    minimap: role("minimap"),
    onSelect: (person, { add }) => selection.choose(person, add),
    onCenter: center,
    onBackground: () => selection.background(),
    // Les champs « De … à … » suivent la vue, sauf pendant qu'on les remplit.
    onPeriod: (from, to) => {
      if (ui.period?.contains(document.activeElement)) return;
      if (ui.periodFrom) ui.periodFrom.value = layout?.undatable ? "" : Math.floor(from);
      if (ui.periodTo) ui.periodTo.value = layout?.undatable ? "" : Math.ceil(to);
    },
  });

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => selection.clear({ focus: true }),
    onKinship: (person) => selection.pick(person),
    events: eventLines,
    place: placeLines,
  });

  /** La barre d'une personne sur la frise ; undefined si elle n'y est pas. */
  function barOf(personId) {
    return layout?.bars.find((candidate) => candidate.person.id === personId);
  }

  const selection = createSelection(role, config, store, {
    panel,
    entry: barOf,
    mark: (bar) => view.select(bar ? bar.person.id : null),
    details: ({ person, places }) => [person, { central: person.id === data.root, data, places }],
    ready: () => Boolean(layout),
    focusPerson: (id) => view.focusPerson(id),
    onPath: () => showKinship(),
    // Un nom du chemin : la frise le désigne, la carte reste sur la première personne.
    onPathName: (person) => {
      if (!view.showPerson(person.id)) {
        setStatus(`${person.display_name} n'est pas sur la frise.`, false, { show: true });
      }
    },
  });
  const { kinship } = selection;
  // Les personnes absentes se disent avant le chemin, dans l'outil.
  if (ui.missing) role("kinship-path")?.before(ui.missing);

  /** Les personnes du chemin qui n'ont pas de barre sur la frise. */
  function missingFrom(path) {
    const shown = new Set(layout.bars.map((bar) => bar.person.id));
    // Une étape « parents » : le chemin passe par leur union, visible si l'un d'eux l'est.
    const ids = path.chain
      .filter((step) => !step.persons.some((id) => shown.has(id)))
      .flatMap((step) => step.persons);
    const persons = new Map(path.persons.map((person) => [person.id, person]));
    return [...new Set(ids)].map((id) => persons.get(id));
  }

  /** Montre (ou retire) le chemin de parenté sur la frise, et signale qui n'y est pas. */
  function showKinship() {
    if (!layout) return;
    const result = kinship?.result();
    const found = Boolean(result?.chain.length);
    const missing = found ? missingFrom(result) : [];
    if (ui.missing) ui.missing.hidden = !missing.length;
    // Le chemin sort de la frise : la chaîne complète est montrée d'emblée.
    const chain = role("kinship-path");
    if (chain) chain.open = missing.length > 0;
    if (missing.length) {
      if (ui.missingNames) {
        ui.missingNames.textContent = missing.map((person) => person.display_name).join(", ");
      }
      if (ui.missingLink) {
        const { de, a } = kinship.state();
        const params = new URLSearchParams({ selection: de });
        writeKinship(params, { de, a });
        ui.missingLink.href = `${urlFor(config.networkUrl, de)}?${params}`;
      }
    }
    selection.follow();
    // Après la carte : la largeur de la frise en dépend.
    view.showPath(
      found
        ? {
            ids: new Set(result.chain.filter((s) => s.persons.length === 1).map((s) => s.persons[0])),
            around: new Set(result.chain.filter((s) => s.persons.length > 1).flatMap((s) => s.persons)),
            unions: new Set(result.unions.map((union) => union.id)),
            filiations: new Set(result.filiations.map((f) => `${f.union}-${f.child}`)),
          }
        : null,
    );
    if (found) selection.reveal(missing.length ? "start" : "nearest");
    let text = statusText();
    if (missing.length) {
      text +=
        missing.length > 1
          ? ` ${missing.length} personnes du chemin de parenté ne sont pas sur la frise.`
          : " Une personne du chemin de parenté n'est pas sur la frise.";
    }
    setStatus(text);
  }

  function pageUrl({ person, ancestors, descendants, partners, selection: selected, de, a }) {
    if (person === null) return config.emptyUrl;
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!partners) params.set("conjoints", "non");
    if (selected !== null) params.set("selection", selected);
    writeKinship(params, { de, a });
    return withQuery(urlFor(config.pageUrl, person), params);
  }

  function navigate(changes) {
    store.push(changes);
    load();
  }

  function showHeader() {
    const root = data?.persons.find((person) => person.id === data.root) ?? null;
    showSubject(ui, root?.display_name ?? "Frise", root);
    setTitle(root ? `Frise · ${root.display_name}` : "Frise");
    for (const [input, output, key] of [
      [ui.ancestors, ui.ancestorsValue, "ancestors"],
      [ui.descendants, ui.descendantsValue, "descendants"],
    ]) {
      if (input && data) {
        showDepthSlider(input, output, { setting: store.state[key], known: data.depth[key], all: "tous" });
      }
    }
    if (ui.partners) ui.partners.checked = store.state.partners;
    for (const control of [ui.root, ui.kinshipOpen]) {
      if (control) control.disabled = !root;
    }
  }

  function statusText() {
    const shown = new Set(layout.bars.map((bar) => bar.person.id));
    const plural = (count, word) => `${count} ${word}${count > 1 ? "s" : ""}`;
    // Les curseurs, au-dessus, disent déjà les générations.
    let text = `${plural(shown.size, "personne")}.`;
    const undated = new Set(layout.bars.filter((bar) => bar.undated).map((bar) => bar.person.id)).size;
    if (layout.undatable) {
      text += " Aucune date connue : les barres sont placées par génération, sans années.";
    } else if (undated) {
      text += ` ${plural(undated, "personne")} sans aucune date, placée${undated > 1 ? "s" : ""} d'après ${undated > 1 ? "leurs" : "ses"} proches (barre vide en pointillés).`;
    }
    return text;
  }

  function load() {
    loader.abort();
    showSearchOrClear(ui, store.state.person);
    if (store.state.person === null) {
      data = null;
      layout = null;
      ui.graph.hidden = true;
      if (ui.help) ui.help.hidden = true;
      panel?.hide();
      showHeader();
      setStatus("Choisissez une personne pour afficher sa frise.");
      openBox(true);
      ui.searchInput?.focus();
      return;
    }
    const current = store.state;
    loader.run({
      loading: "Chargement de la frise…",
      failure: "La frise n'a pas pu être affichée.",
      onError: () => openBox(true),
      work: async (signal) => {
        data = await getJSON(
          urlFor(config.api, current.person),
          {
            ascendants: current.ancestors ?? config.allGenerations,
            descendants: current.descendants ?? config.allGenerations,
            conjoints: current.partners,
            profondeur: true,
          },
          { signal },
        );
        layout = layoutTimeline(data, { partners: current.partners });
        showHeader();
        ui.graph.hidden = false;
        if (ui.help) ui.help.hidden = false;
        if (store.state.selection !== null && !barOf(store.state.selection)) {
          store.replace({ selection: null });
        }
        view.render(layout);
        // Le chemin de parenté reprend sa place.
        showKinship();
      },
    });
  }

  // Le chemin suit l'entrée d'historique.
  store.onBack({ selection: null, de: null, a: null }, () => {
    // L'ancien dessin est oublié d'abord : le lien de parenté restauré ne doit pas y
    // chercher la personne sélectionnée.
    layout = null;
    selection.restore();
    load();
  });

  onEscape(mount, {
    searchForm: ui.searchForm,
    kinship: selection.element(),
    isOpen: selection.isOpen,
    close: () => selection.clear({ focus: true }),
  });

  /** Un réglage de la frise : sans personne centrale, il est seulement retenu. */
  function setting(changes) {
    if (store.state.person === null) store.set(changes);
    else navigate(changes);
  }

  // Générations : la frise change quand on lâche le curseur.
  for (const [input, output, key] of [
    [ui.ancestors, ui.ancestorsValue, "ancestors"],
    [ui.descendants, ui.descendantsValue, "descendants"],
  ]) {
    bindDepthSlider(input, output, "tous", (value) => setting({ [key]: value }));
  }
  ui.partners?.addEventListener("change", () => setting({ partners: ui.partners.checked }));

  ui.period?.addEventListener("submit", (event) => {
    event.preventDefault();
    const from = integer(ui.periodFrom?.value);
    const to = integer(ui.periodTo?.value);
    if (from === null || to === null) return;
    view.showPeriod(Math.min(from, to), Math.max(from, to, Math.min(from, to) + 1));
  });
  // Sur petit écran, la boîte se replie pour laisser voir le résultat.
  ui.root?.addEventListener("click", () => {
    openBox(false);
    view.home();
  });
  ui.kinshipOpen?.addEventListener("click", () => {
    if (!kinship || kinship.isOpen() || !layout) return;
    openBox(false);
    // L'outil s'ouvre dans la carte : avec la personne sélectionnée en premier, s'il y en a une.
    selection.open(barOf(store.state.selection)?.person);
    selection.reveal();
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
  kinship?.set({ de: store.state.de, a: store.state.a });
  load();
}
