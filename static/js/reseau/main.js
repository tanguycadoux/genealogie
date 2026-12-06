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
// personne) et « Ouvrir la fiche ». Échap, le bouton « Fermer » ou un clic sur le fond
// ferment le panneau. L'adresse de la page suit (history) : la personne centrale et les
// degrés (une entrée d'historique par recentrage), la sélection (?selection=, sans
// nouvelle entrée).
//
// Disposition (#53) : un seul plan pour tous les réseaux, enregistré en base. Une
// personne glissée reste où on la pose (épinglée) ; « Libérer la position » (panneau) la
// rend aux forces ; « Réinitialiser la disposition » efface tout. Les positions calculées
// sont aussi enregistrées quand le graphe est au repos, pour le retrouver identique.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { lifeDates } from "../shared/people.js";
import { buildGraph, familyIndex, neighborhood, relatives } from "./graph.js";
import { createPanel } from "./panel.js";
import { createSaver } from "./positions.js";
import { createView } from "./view.js";

/** Nombre de résultats montrés par la recherche. */
const SEARCH_LIMIT = 10;

for (const mount of document.querySelectorAll("[data-reseau]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ou l'adresse ; null s'il est vide ou invalide. */
function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

function start(mount) {
  const config = {
    api: mount.dataset.api,
    search: mount.dataset.search,
    personUrl: mount.dataset.personUrl,
    pageUrl: mount.dataset.pageUrl,
    wholeUrl: mount.dataset.wholeUrl,
    positions: mount.dataset.positions,
    positionUrl: mount.dataset.positionUrl,
    csrf: mount.dataset.csrf,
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
    degrees: role("degrees"),
    degreesValue: role("degrees-value"),
    whole: role("whole")?.querySelector("button"),
    fit: role("fit")?.querySelector("button"),
    reset: role("reset")?.querySelector("button"),
    saveStatus: role("save-status"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre. Le lien
  // vers la fiche de la personne centrale, lui, ne sert que sans JavaScript : le panneau
  // de la personne sélectionnée le remplace (un seul « Ouvrir la fiche » à l'écran).
  for (const element of [ui.controls, ui.graph, ui.help]) element?.removeAttribute("hidden");
  if (ui.personLink) ui.personLink.hidden = true;

  // État affiché : la personne centrale (null : réseau entier), les degrés choisis
  // (null : défaut de l'API) et la personne sélectionnée (null : aucune). Il est aussi
  // dans l'historique du navigateur.
  let state = {
    person: integer(mount.dataset.person),
    degrees: integer(mount.dataset.degrees),
    selection: integer(new URLSearchParams(location.search).get("selection")),
  };
  // Dernière personne centrale, pour revenir du réseau entier.
  let lastPerson = state.person;
  let request = null;
  // Données du réseau affiché : la réponse de l'API et l'index de la famille.
  let network = null;
  let family = null;
  // Suffixe du titre de la page (« · Généalogie »), gardé tel que la page l'a écrit.
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const center = (person) => {
    if (person.id === state.person) return;
    navigate({ person: person.id, degrees: state.degrees, selection: state.selection });
  };

  // Enregistrement de la disposition : sans URL (page d'un autre gabarit), rien.
  const saver = config.positions && config.positionUrl
    ? createSaver(config, {
        isBusy: () => view.isDragging(),
        onError: (message) => setSaveStatus(message),
        onSaved: () => setSaveStatus(""),
      })
    : null;

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    panelId: ui.panel?.id,
    onSelect: (person) => select(person.id, { focus: true }),
    onCenter: center,
    onBackground: () => select(null),
    onPin: (node) => {
      saver?.pin(node);
      // Le bouton « Libérer la position » apparaît si elle est sélectionnée.
      if (node.person.id === state.selection) showSelection(false);
    },
    onSettle: (nodes) => saver?.settle(nodes),
  });

  const panel = createPanel(role, config, {
    onSelect: (person) => select(person.id, { focus: true }),
    onCenter: center,
    onScope: () => showSelection(false),
    onRelease: (person) => {
      view.release(person.id);
      showSelection(false);
      saver?.release(person.id).catch(() => {});
    },
    onClose: () => select(null, { focus: true }),
  });

  function setSaveStatus(text) {
    if (ui.saveStatus) ui.saveStatus.textContent = text;
  }

  function pageUrl({ person, degrees, selection }) {
    const url = person === null ? config.wholeUrl : urlFor(config.pageUrl, person);
    const params = new URLSearchParams();
    if (person !== null && degrees !== null) params.set("degres", degrees);
    if (selection !== null) params.set("selection", selection);
    return params.size ? `${url}?${params}` : url;
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  /**
   * Sélectionne une personne du réseau affiché (null : ferme le panneau). La sélection
   * remplace l'entrée courante de l'historique : pas une entrée par clic.
   */
  function select(personId, { focus = false } = {}) {
    const previous = state.selection;
    state = { ...state, selection: personId };
    history.replaceState(state, "", pageUrl(state));
    showSelection(focus);
    // Fermeture au clavier : le focus revient au nœud d'où l'on venait.
    if (personId === null && previous !== null && focus) view.focusNode(previous);
  }

  /** Montre la sélection de l'état courant : anneau, panneau, réseau proche en évidence. */
  function showSelection(focus) {
    const person = state.selection !== null ? family?.persons.get(state.selection) : null;
    if (!person) {
      view.select(null);
      view.highlight(null);
      panel?.hide();
      return;
    }
    view.select(person.id);
    view.highlight(neighborhood(family, person.id, panel ? panel.scope() : 1));
    panel?.show(person, relatives(family, person.id), {
      expandable: person.expandable,
      central: person.id === network.root,
      pinned: Boolean(saver) && view.isPinned(person.id),
      focus,
    });
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Met à jour l'en-tête et les commandes d'après le réseau reçu. */
  function showHeader() {
    const root = network.persons.find((person) => person.id === network.root) ?? null;
    const title = root ? `Réseau · ${root.display_name}` : "Réseau entier";
    if (ui.title) ui.title.textContent = title;
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    document.title = `${title}${titleSuffix}`;
    if (ui.degrees) {
      ui.degrees.disabled = !root;
      if (network.degrees !== null) ui.degrees.value = network.degrees;
      if (ui.degreesValue) ui.degreesValue.textContent = root ? ui.degrees.value : "–";
    }
    if (ui.whole) {
      ui.whole.setAttribute("aria-pressed", String(!root));
      // Depuis le réseau entier, le bouton ramène à la dernière personne centrale.
      ui.whole.disabled = !root && lastPerson === null;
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
    const degrees = `${network.degrees} degré${network.degrees > 1 ? "s" : ""}`;
    return `${people} à ${degrees} au plus.`;
  }

  /**
   * Charge et dessine le réseau de l'état courant ; annule un chargement en cours.
   * `fresh` : ne pas repartir des positions affichées (après une réinitialisation).
   */
  async function load({ fresh = false } = {}) {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement du réseau…");
    try {
      network = await getJSON(
        config.api,
        current.person === null ? {} : { personne: current.person, degres: current.degrees },
        { signal },
      );
      family = familyIndex(network);
      if (current.person !== null) lastPerson = current.person;
      showHeader();
      view.render(buildGraph(network, fresh ? new Map() : view.positions()));
      // Une sélection hors du nouveau réseau est oubliée.
      if (state.selection !== null && !family.persons.has(state.selection)) {
        state = { ...state, selection: null };
        history.replaceState(state, "", pageUrl(state));
      }
      showSelection(false);
      setStatus(statusText());
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(
        error instanceof ApiError ? error.message : "Le graphe n'a pas pu être affiché.",
        true,
      );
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

  // Degrés : la valeur suit le curseur ; le graphe change quand on le lâche.
  ui.degrees?.addEventListener("input", () => {
    if (ui.degreesValue) ui.degreesValue.textContent = ui.degrees.value;
  });
  ui.degrees?.addEventListener("change", () => {
    if (state.person !== null) navigate({ ...state, degrees: integer(ui.degrees.value) });
  });

  ui.whole?.addEventListener("click", () => {
    if (state.person !== null) navigate({ ...state, person: null });
    else if (lastPerson !== null) navigate({ ...state, person: lastPerson });
  });

  ui.fit?.addEventListener("click", () => view.fit());

  if (saver) {
    ui.reset?.addEventListener("click", async () => {
      const ok = window.confirm(
        "Réinitialiser la disposition ? Toutes les positions enregistrées, y compris celles " +
          "placées à la main, seront effacées pour tous les réseaux.",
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

  setUpSearch(config, ui, (person) =>
    navigate({ person: person.id, degrees: state.degrees, selection: null }),
  );

  history.replaceState(state, "", location.href);
  load();
}


/** Recherche d'une personne (API /personnes?q=), pour centrer le graphe sur elle. */
function setUpSearch(config, ui, choose) {
  const { searchForm: form, searchInput: input, searchResults: list } = ui;
  if (!form || !input || !list) return;
  let request = null;

  function close() {
    list.hidden = true;
    list.replaceChildren();
  }

  function item(content) {
    const li = document.createElement("li");
    if (typeof content === "string") {
      li.className = "px-4 py-2 text-sm text-on-surface-variant";
      li.textContent = content;
    } else {
      li.append(content);
    }
    return li;
  }

  function personButton(person) {
    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "flex w-full flex-col items-start px-4 py-2 text-left hover:bg-surface-container-high focus-visible:bg-surface-container-high focus-visible:outline-none";
    const name = document.createElement("span");
    name.className = "font-medium";
    name.textContent = person.display_name;
    button.append(name);
    const dates = lifeDates(person);
    if (dates) {
      const small = document.createElement("span");
      small.className = "text-sm text-on-surface-variant";
      small.textContent = dates;
      button.append(small);
    }
    button.addEventListener("click", () => {
      close();
      input.value = "";
      choose(person);
    });
    return button;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const q = input.value.trim();
    if (!q) return close();
    request?.abort();
    request = new AbortController();
    try {
      const found = await getJSON(config.search, { q, limite: SEARCH_LIMIT }, { signal: request.signal });
      const items = found.results.map((person) => item(personButton(person)));
      if (!items.length) items.push(item(`Aucune personne ne correspond à « ${q} ».`));
      if (found.more) items.push(item("D'autres personnes correspondent : précisez la recherche."));
      list.replaceChildren(...items);
      list.hidden = false;
      list.querySelector("button")?.focus();
    } catch (error) {
      if (error.name === "AbortError") return;
      list.replaceChildren(item(error instanceof ApiError ? error.message : "La recherche a échoué."));
      list.hidden = false;
    }
  });

  // Échap ferme la liste ; un clic ailleurs aussi.
  form.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !list.hidden) {
      close();
      input.focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (!form.contains(event.target)) close();
  });
}
