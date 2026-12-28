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

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { lifeDates } from "../shared/people.js";
import { setUpSearch } from "../shared/search.js";
import { layoutTimeline } from "./layout.js";
import { createPanel } from "./panel.js";
import { createView } from "./view.js";

// Générations d'ascendants demandées quand l'adresse n'en précise pas (comme l'arbre ; l'API,
// elle, n'en donne aucune par défaut).
const DEFAULT_ANCESTORS = 3;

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
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const button = (name) => role(name)?.querySelector("button");
  const ui = {
    title: role("title"),
    dates: role("dates"),
    personLink: role("person-link"),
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
  };
  if (!ui.graph || !ui.tooltip) return;

  ui.controls?.removeAttribute("hidden");
  if (ui.personLink) ui.personLink.hidden = true;

  let state = {
    person: integer(mount.dataset.person),
    ancestors: integer(mount.dataset.ancestors),
    descendants: integer(mount.dataset.descendants),
    partners: mount.dataset.partners !== "non",
    selection: integer(new URLSearchParams(location.search).get("selection")),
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
    onSelect: (person) => select(person.id, { focus: true }),
    onCenter: center,
    onBackground: () => select(null),
    // Les champs « De … à … » suivent la vue, sauf pendant qu'on les remplit.
    onPeriod: (from, to) => {
      if (ui.period?.contains(document.activeElement)) return;
      if (ui.periodFrom) ui.periodFrom.value = layout?.undatable ? "" : Math.floor(from);
      if (ui.periodTo) ui.periodTo.value = layout?.undatable ? "" : Math.ceil(to);
    },
  });

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => select(null, { focus: true }),
  });

  function pageUrl({ person, ancestors, descendants, partners, selection }) {
    if (person === null) return config.emptyUrl;
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!partners) params.set("conjoints", "non");
    if (selection !== null) params.set("selection", selection);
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
    if (bar) panel?.show(bar.person, data, { places: bar.places, focus });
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
    document.title = `${title}${titleSuffix}`;
    for (const [input, output, value] of [
      [ui.ancestors, ui.ancestorsValue, data?.ancestors],
      [ui.descendants, ui.descendantsValue, data?.descendants],
    ]) {
      if (!input) continue;
      if (value !== undefined) input.value = value;
      if (output) output.textContent = input.value;
    }
    if (ui.partners) ui.partners.checked = state.partners;
    for (const control of [ui.zoomIn, ui.zoomOut, ui.root, ui.fit]) if (control) control.disabled = !root;
  }

  function statusText() {
    const shown = new Set(layout.bars.map((bar) => bar.person.id));
    const plural = (count, word) => `${count} ${word}${count > 1 ? "s" : ""}`;
    let text =
      `${plural(shown.size, "personne")} : ascendants sur ${plural(data.ancestors, "génération")}, ` +
      `descendants sur ${plural(data.descendants, "génération")}.`;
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
        { ascendants: current.ancestors ?? DEFAULT_ANCESTORS, descendants: current.descendants, conjoints: current.partners },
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
      showSelection(false);
      setStatus(statusText());
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(error instanceof ApiError ? error.message : "La frise n'a pas pu être affichée.", true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { selection: null, ...event.state };
    load();
  });

  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || state.selection === null) return;
    if (ui.searchForm?.contains(event.target)) return;
    select(null, { focus: true });
  });

  // Générations : la valeur suit le curseur ; la frise change quand on le lâche.
  for (const [input, output, key] of [
    [ui.ancestors, ui.ancestorsValue, "ancestors"],
    [ui.descendants, ui.descendantsValue, "descendants"],
  ]) {
    input?.addEventListener("input", () => {
      if (output) output.textContent = input.value;
    });
    input?.addEventListener("change", () => {
      const value = integer(input.value);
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
  ui.root?.addEventListener("click", () => view.home());
  ui.fit?.addEventListener("click", () => view.fit());

  setUpSearch(config, ui, (person) => navigate({ ...state, person: person.id, selection: null }));

  history.replaceState(state, "", location.href);
  load();
}
