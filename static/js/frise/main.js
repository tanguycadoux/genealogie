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

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import { depthSetting, labelDepth, showDepthSlider } from "../shared/depth.js";
import { createKinshipTool, readKinship, writeKinship } from "../shared/kinship.js";
import { lifeDates } from "../shared/people.js";
import { setUpSearch } from "../shared/search.js";
import { layoutTimeline } from "./layout.js";
import { createPanel } from "./panel.js";
import { createView } from "./view.js";

for (const mount of document.querySelectorAll("[data-frise]")) {
  start(mount);
}

function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

function start(mount) {
  const config = {
    api: mount.dataset.api,
    search: mount.dataset.search,
    personUrl: mount.dataset.personUrl,
    mapUrl: mount.dataset.mapUrl,
    pageUrl: mount.dataset.pageUrl,
    emptyUrl: mount.dataset.emptyUrl,
    treeUrl: mount.dataset.treeUrl,
    networkUrl: mount.dataset.networkUrl,
    kinship: mount.dataset.kinship,
    person: mount.dataset.personApi,
    allGenerations: integer(mount.dataset.allGenerations),
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const button = (name) => role(name)?.querySelector("button");
  const ui = {
    title: role("title"),
    dates: role("dates"),
    box: role("box"),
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
    zoomIn: button("zoom-in"),
    zoomOut: button("zoom-out"),
    root: button("root"),
    fit: button("fit"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
    kinshipOpen: button("kinship-open"),
    missing: role("kinship-missing"),
    missingNames: role("kinship-missing-names"),
    missingLink: role("kinship-missing-link")?.querySelector("a"),
  };
  if (!ui.graph || !ui.tooltip) return;

  ui.controls?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());

  let state = {
    person: integer(mount.dataset.person),
    ancestors: integer(mount.dataset.ancestors),
    descendants: integer(mount.dataset.descendants),
    partners: mount.dataset.partners !== "non",
    selection: integer(new URLSearchParams(location.search).get("selection")),
    ...readKinship(location.search),
  };
  let request = null;
  let data = null;
  let layout = null;
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const center = (person) => {
    if (person.id === state.person) return;
    navigate({ ...state, person: person.id, selection: null });
  };

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    panelId: role("panel")?.id,
    panel: role("panel"),
    controls: ui.box,
    onSelect: (person, { add }) => choose(person, add),
    onCenter: center,
    // Un clic dans le vide efface tout : la sélection et le lien de parenté. Sauf quand
    // l'outil attend une personne du dessin : le clic l'a seulement manquée.
    onBackground: () => {
      if (!kinship?.isAiming()) clear();
    },
    // Les champs « De … à … » suivent la vue, sauf pendant qu'on les remplit.
    onPeriod: (from, to) => {
      if (ui.period?.contains(document.activeElement)) return;
      if (ui.periodFrom) ui.periodFrom.value = layout?.undatable ? "" : Math.floor(from);
      if (ui.periodTo) ui.periodTo.value = layout?.undatable ? "" : Math.ceil(to);
    },
  });

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => clear({ focus: true }),
    onKinship: (person) => {
      kinship?.pick(person);
      revealKinship();
    },
  });

  const kinship = createKinshipTool(role, config, {
    onChange: () => showKinship(),
    onState: (people) => {
      state = { ...state, ...people };
      history.replaceState(state, "", pageUrl(state));
      followFirst();
    },
    // Un nom du chemin : la frise le désigne, la carte reste sur la première personne.
    onSelect: (person) => {
      if (!view.showPerson(person.id)) setStatus(`${person.display_name} n'est pas sur la frise.`);
    },
  });
  // Les personnes absentes se disent avant le chemin, dans l'outil.
  if (ui.missing) role("kinship-path")?.before(ui.missing);
  if (!kinship) {
    role("kinship-open")?.setAttribute("hidden", "");
    role("panel-kinship")?.setAttribute("hidden", "");
  }

  /** Ferme la carte : la sélection, et le lien de parenté avec elle. */
  function clear(options) {
    kinship?.close();
    select(null, options);
  }

  /** L'outil est au bas de la carte : le fait défiler jusqu'à la vue. */
  function revealKinship(block = "nearest") {
    // Après le remplissage de la carte, qui en change la hauteur.
    requestAnimationFrame(() => role("kinship")?.scrollIntoView({ block }));
  }

  /** La carte est celle de la première personne du lien, tant que l'outil est ouvert. */
  function followFirst() {
    if (kinship?.isOpen()) state = { ...state, selection: kinship.state().de };
    history.replaceState(state, "", pageUrl(state));
    showSelection(false);
  }

  /**
   * Un clic sur une barre : pour la place de l'outil qui l'attend, s'il y en a une. Sinon
   * la personne est sélectionnée et, l'outil ouvert, devient la première d'un nouveau lien.
   * Avec Ctrl, elle est la seconde (outil fermé : après la personne déjà sélectionnée).
   */
  function choose(person, add) {
    if (kinship?.take(person)) return;
    if (!add || !kinship) {
      if (kinship?.isOpen()) kinship.set({ de: person.id, a: null }, { notify: true });
      select(person.id, { focus: true });
      return;
    }
    const first = kinship.isOpen() ? kinship.state().de : state.selection;
    if (first === null) kinship.pick(person);
    else if (first !== person.id) kinship.set({ de: first, a: person.id }, { notify: true });
  }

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
    followFirst();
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
    if (found) revealKinship(missing.length ? "start" : "nearest");
    let text = statusText();
    if (missing.length) {
      text +=
        missing.length > 1
          ? ` ${missing.length} personnes du chemin de parenté ne sont pas sur la frise.`
          : " Une personne du chemin de parenté n'est pas sur la frise.";
    }
    setStatus(text);
  }

  function pageUrl({ person, ancestors, descendants, partners, selection, de, a }) {
    if (person === null) return config.emptyUrl;
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!partners) params.set("conjoints", "non");
    if (selection !== null) params.set("selection", selection);
    writeKinship(params, { de, a });
    const url = urlFor(config.pageUrl, person);
    return params.size ? `${url}?${params}` : url;
  }

  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  function select(personId, { focus = false } = {}) {
    const previous = state.selection;
    state = { ...state, selection: personId };
    history.replaceState(state, "", pageUrl(state));
    showSelection(focus);
    if (personId === null && previous !== null && focus) view.focusPerson(previous);
  }

  function showSelection(focus) {
    const bar = state.selection !== null && layout
      ? layout.bars.find((candidate) => candidate.person.id === state.selection)
      : null;
    view.select(bar ? bar.person.id : null);
    const kinshipButton = role("panel-kinship");
    if (kinshipButton) kinshipButton.hidden = !kinship || kinship.isOpen();
    if (bar) panel?.show(bar.person, data, { places: bar.places, focus });
    // La première personne d'un lien peut être hors de la frise : la carte garde l'outil.
    else if (layout && kinship?.isOpen()) panel?.showBlank();
    else panel?.hide();
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  function showHeader() {
    const root = data?.persons.find((person) => person.id === data.root) ?? null;
    const title = root ? `Frise · ${root.display_name}` : "Frise";
    if (ui.title) ui.title.textContent = title;
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    if (ui.toggleName) ui.toggleName.textContent = root ? root.display_name : "";
    document.title = `${title}${titleSuffix}`;
    for (const [input, output, key] of [
      [ui.ancestors, ui.ancestorsValue, "ancestors"],
      [ui.descendants, ui.descendantsValue, "descendants"],
    ]) {
      if (input && data) {
        showDepthSlider(input, output, { setting: state[key], known: data.depth[key], all: "tous" });
      }
    }
    if (ui.partners) ui.partners.checked = state.partners;
    for (const control of [ui.zoomIn, ui.zoomOut, ui.root, ui.fit, ui.kinshipOpen]) {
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

  async function load() {
    request?.abort();
    if (state.person === null) {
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
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement de la frise…");
    try {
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
      if (state.selection !== null && !layout.bars.some((bar) => bar.person.id === state.selection)) {
        state = { ...state, selection: null };
        history.replaceState(state, "", pageUrl(state));
      }
      view.render(layout);
      // Le chemin de parenté reprend sa place.
      showKinship();
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(error instanceof ApiError ? error.message : "La frise n'a pas pu être affichée.", true);
      openBox(true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { selection: null, de: null, a: null, ...event.state };
    // Le chemin suit l'entrée d'historique.
    if (kinship) {
      if (state.de === null && state.a === null) kinship.close();
      else kinship.set(state);
    }
    load();
  });

  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || (state.selection === null && !kinship?.isOpen())) return;
    if (ui.searchForm?.contains(event.target)) return;
    // composedPath : la liste d'une recherche a pu retirer l'élément visé entre-temps.
    if (event.composedPath().includes(role("kinship"))) return;
    clear({ focus: true });
  });

  // Générations : la valeur suit le curseur ; la frise change quand on le lâche.
  for (const [input, output, key] of [
    [ui.ancestors, ui.ancestorsValue, "ancestors"],
    [ui.descendants, ui.descendantsValue, "descendants"],
  ]) {
    input?.addEventListener("input", () => labelDepth(input, output, "tous"));
    input?.addEventListener("change", () => {
      const value = depthSetting(input);
      if (state.person === null) state = { ...state, [key]: value };
      else navigate({ ...state, [key]: value });
    });
  }
  ui.partners?.addEventListener("change", () => {
    const partners = ui.partners.checked;
    if (state.person === null) state = { ...state, partners };
    else navigate({ ...state, partners });
  });

  ui.period?.addEventListener("submit", (event) => {
    event.preventDefault();
    const from = integer(ui.periodFrom?.value);
    const to = integer(ui.periodTo?.value);
    if (from === null || to === null) return;
    view.showPeriod(Math.min(from, to), Math.max(from, to, Math.min(from, to) + 1));
  });
  ui.zoomIn?.addEventListener("click", () => view.zoomBy(1));
  ui.zoomOut?.addEventListener("click", () => view.zoomBy(-1));
  // Sur petit écran, la boîte se replie pour laisser voir le résultat.
  for (const [control, frame] of [[ui.root, view.home], [ui.fit, view.fit]]) {
    control?.addEventListener("click", () => {
      openBox(false);
      frame();
    });
  }
  ui.kinshipOpen?.addEventListener("click", () => {
    if (!kinship || kinship.isOpen() || !layout) return;
    openBox(false);
    const bar = layout.bars.find((candidate) => candidate.person.id === state.selection);
    // L'outil s'ouvre dans la carte : avec la personne sélectionnée en premier, s'il y en a une.
    if (bar) kinship.pick(bar.person);
    else {
      panel?.showBlank();
      kinship.open();
    }
    revealKinship();
  });

  setUpSearch(config, ui, (person) => {
    openBox(false);
    navigate({ ...state, person: person.id, selection: null });
  });

  history.replaceState(state, "", location.href);
  kinship?.set({ de: state.de, a: state.a });
  load();
}
