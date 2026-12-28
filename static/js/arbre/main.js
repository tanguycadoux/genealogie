// Arbre classique (#16) : point d'entrée du module.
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
// Les positions sont calculées (layout.js) à chaque chargement : rien n'est enregistré.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { lifeDates } from "../shared/people.js";
import { setUpSearch } from "../shared/search.js";
import { layoutTree } from "./layout.js";
import { createPanel } from "./panel.js";
import { createView } from "./view.js";

for (const mount of document.querySelectorAll("[data-arbre]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ; null s'il est vide ou invalide. */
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
    networkUrl: mount.dataset.networkUrl,
    timelineUrl: mount.dataset.timelineUrl,
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const ui = {
    title: role("title"),
    dates: role("dates"),
    personLink: role("person-link"),
    controls: role("controls"),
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
    root: role("root")?.querySelector("button"),
    fit: role("fit")?.querySelector("button"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre. Le lien
  // vers la fiche de la personne centrale ne sert que sans JavaScript : le panneau le
  // remplace (un seul « Ouvrir la fiche » à l'écran).
  ui.controls?.removeAttribute("hidden");
  if (ui.personLink) ui.personLink.hidden = true;

  // État affiché : la personne centrale (null : aucune, il faut en choisir une), les
  // générations d'ascendants et de descendants (null : défaut de l'API), la fratrie, et
  // la personne sélectionnée. Il est aussi dans l'historique du navigateur.
  let state = {
    person: integer(mount.dataset.person),
    ancestors: integer(mount.dataset.ancestors),
    descendants: integer(mount.dataset.descendants),
    siblings: mount.dataset.siblings !== "non",
    selection: integer(new URLSearchParams(location.search).get("selection")),
  };
  let request = null;
  // Données de l'arbre affiché : la réponse de l'API et sa disposition.
  let tree = null;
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
    panelId: ui.panel?.id,
    onSelect: (person) => select(person.id, { focus: true }),
    onCenter: center,
    onBackground: () => select(null),
  });

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => select(null, { focus: true }),
  });

  function pageUrl({ person, ancestors, descendants, siblings, selection }) {
    if (person === null) return config.emptyUrl;
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!siblings) params.set("fratrie", "non");
    if (selection !== null) params.set("selection", selection);
    const url = urlFor(config.pageUrl, person);
    return params.size ? `${url}?${params}` : url;
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  /** Sélectionne une personne (null : ferme le panneau), sans nouvelle entrée d'historique. */
  function select(personId, { focus = false } = {}) {
    const previous = state.selection;
    state = { ...state, selection: personId };
    history.replaceState(state, "", pageUrl(state));
    showSelection(focus);
    if (personId === null && previous !== null && focus) view.focusPerson(previous);
  }

  function showSelection(focus) {
    const person = state.selection !== null && layout
      ? layout.cards.find((card) => card.person.id === state.selection)
      : null;
    if (!person) {
      view.select(null);
      panel?.hide();
      return;
    }
    view.select(person.person.id);
    panel?.show(person.person, {
      central: person.person.id === tree.root,
      places: person.places,
      focus,
    });
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Met à jour l'en-tête et les réglages d'après l'arbre reçu (ou son absence). */
  function showHeader() {
    const root = tree?.persons.find((person) => person.id === tree.root) ?? null;
    const title = root ? `Arbre · ${root.display_name}` : "Arbre";
    if (ui.title) ui.title.textContent = title;
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    document.title = `${title}${titleSuffix}`;
    for (const [input, output, value] of [
      [ui.ancestors, ui.ancestorsValue, tree?.ancestors],
      [ui.descendants, ui.descendantsValue, tree?.descendants],
    ]) {
      if (!input) continue;
      if (value !== undefined) input.value = value;
      if (output) output.textContent = input.value;
    }
    if (ui.siblings) ui.siblings.checked = state.siblings;
    for (const button of [ui.root, ui.fit]) if (button) button.disabled = !root;
  }

  function statusText() {
    const count = tree.persons.length;
    const places = layout.cards.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    const repeated = places > count ? ` (${places} places : implexe)` : "";
    const generations = (count) => `${count} génération${count > 1 ? "s" : ""}`;
    return (
      `${people}${repeated} : ascendants sur ${generations(tree.ancestors)}, ` +
      `descendants sur ${generations(tree.descendants)}.`
    );
  }

  /** Charge et dessine l'arbre de l'état courant ; annule un chargement en cours. */
  async function load() {
    request?.abort();
    if (state.person === null) {
      tree = null;
      layout = null;
      ui.graph.hidden = true;
      if (ui.help) ui.help.hidden = true;
      panel?.hide();
      showHeader();
      setStatus("Choisissez une personne pour afficher son arbre.");
      ui.searchInput?.focus();
      return;
    }
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement de l'arbre…");
    try {
      tree = await getJSON(
        urlFor(config.api, current.person),
        {
          ascendants: current.ancestors,
          descendants: current.descendants,
          fratrie: current.siblings,
        },
        { signal },
      );
      layout = layoutTree(tree);
      showHeader();
      // La zone doit être visible avant le dessin (mesure du texte des cartes).
      ui.graph.hidden = false;
      if (ui.help) ui.help.hidden = false;
      view.render(layout);
      // Une sélection hors du nouvel arbre est oubliée.
      if (state.selection !== null && !layout.cards.some((card) => card.person.id === state.selection)) {
        state = { ...state, selection: null };
        history.replaceState(state, "", pageUrl(state));
      }
      showSelection(false);
      setStatus(statusText());
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(error instanceof ApiError ? error.message : "L'arbre n'a pas pu être affiché.", true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  // Précédent et suivant du navigateur.
  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { selection: null, ...event.state };
    load();
  });

  // Échap ferme le panneau (sauf dans la liste de recherche, qui gère sa propre Échap).
  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || state.selection === null) return;
    if (ui.searchForm?.contains(event.target)) return;
    select(null, { focus: true });
  });

  // Générations : la valeur suit le curseur ; l'arbre change quand on le lâche.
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
  ui.siblings?.addEventListener("change", () => {
    const siblings = ui.siblings.checked;
    if (state.person === null) state = { ...state, siblings };
    else navigate({ ...state, siblings });
  });

  ui.root?.addEventListener("click", () => view.focusRoot());
  ui.fit?.addEventListener("click", () => view.fit());

  setUpSearch(config, ui, (person) => navigate({ ...state, person: person.id, selection: null }));

  history.replaceState(state, "", location.href);
  load();
}
