// Graphe en réseau des personnes (#42) : point d'entrée du module.
//
// Le module ne lit que l'API (GET /api/v1/reseau, et /api/v1/personnes pour la
// recherche). La page lui fournit un point de montage, l'élément [data-reseau], dont les
// attributs data-* donnent les URL et la personne de départ (voir
// apps/core/templates/core/network.html et docs/architecture.md). Les éléments
// [data-role] qu'il contient (titre, commandes, zone du graphe…) sont facultatifs.
//
// Ergonomie : un clic (ou Entrée) sur une personne recentre le graphe sur elle ; le
// bouton « Ouvrir la fiche » mène à la fiche de la personne centrale. L'adresse de la
// page suit (history) : précédent et suivant du navigateur, lien partageable.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { lifeDates } from "../shared/people.js";
import { buildGraph } from "./graph.js";
import { createView } from "./view.js";

/** Nombre de résultats montrés par la recherche. */
const SEARCH_LIMIT = 10;

for (const mount of document.querySelectorAll("[data-reseau]")) {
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
    pageUrl: mount.dataset.pageUrl,
    wholeUrl: mount.dataset.wholeUrl,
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
    degrees: role("degrees"),
    degreesValue: role("degrees-value"),
    whole: role("whole")?.querySelector("button"),
    fit: role("fit")?.querySelector("button"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  for (const element of [ui.controls, ui.graph, ui.help]) element?.removeAttribute("hidden");

  // État affiché : la personne centrale (null : réseau entier) et les degrés choisis
  // (null : défaut de l'API). Il est aussi dans l'historique du navigateur.
  let state = { person: integer(mount.dataset.person), degrees: integer(mount.dataset.degrees) };
  // Dernière personne centrale, pour revenir du réseau entier.
  let lastPerson = state.person;
  let request = null;
  // Suffixe du titre de la page (« · Généalogie »), gardé tel que la page l'a écrit.
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    onActivate: (person) => {
      if (person.id !== state.person) navigate({ person: person.id, degrees: state.degrees });
    },
  });

  function pageUrl({ person, degrees }) {
    if (person === null) return config.wholeUrl;
    const url = urlFor(config.pageUrl, person);
    return degrees === null ? url : `${url}?degres=${degrees}`;
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Met à jour l'en-tête et les commandes d'après le réseau reçu. */
  function showHeader(network) {
    const root = network.persons.find((person) => person.id === network.root) ?? null;
    const title = root ? `Réseau · ${root.display_name}` : "Réseau entier";
    if (ui.title) ui.title.textContent = title;
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    document.title = `${title}${titleSuffix}`;
    if (ui.personLink) {
      ui.personLink.hidden = !root;
      const link = ui.personLink.querySelector("a");
      if (root && link) link.href = urlFor(config.personUrl, root.id);
    }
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

  function statusText(network) {
    const count = network.persons.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    if (network.truncated) {
      const which =
        network.root === null ? "les premières saisies" : "les plus proches de la personne centrale";
      return `Réseau tronqué : seules ${people} sont affichées (${which}), la limite étant atteinte.`;
    }
    if (network.root === null) {
      return `Réseau entier : ${people}. Cliquez sur une personne pour centrer le graphe sur elle.`;
    }
    const degrees = `${network.degrees} degré${network.degrees > 1 ? "s" : ""}`;
    return `${people} à ${degrees} au plus.`;
  }

  /** Charge et dessine le réseau de l'état courant ; annule un chargement en cours. */
  async function load() {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement du réseau…");
    try {
      const network = await getJSON(
        config.api,
        current.person === null ? {} : { personne: current.person, degres: current.degrees },
        { signal },
      );
      if (current.person !== null) lastPerson = current.person;
      showHeader(network);
      view.render(buildGraph(network, view.positions()));
      setStatus(statusText(network));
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
    state = event.state;
    load();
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

  setUpSearch(config, ui, (person) => navigate({ person: person.id, degrees: state.degrees }));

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
