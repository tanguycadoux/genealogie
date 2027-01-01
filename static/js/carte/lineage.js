// Ce que les deux pages de la carte (lieux et migrations) ont en commun : la lignée
// affichée (une personne, une branche, des générations), son titre, ses réglages, son
// adresse et ses paramètres de l'API. Le reste du socle est dans shared/display.js.

import { urlFor } from "../shared/api.js";
import { bindDepthSlider, showDepthSlider } from "../shared/depth.js";
import { integer, titleWriter, withQuery } from "../shared/display.js";
import { lifeDates } from "../shared/people.js";

/** La lignée demandée par le point de montage (`person` null : tous les lieux). */
export function readLineage(mount) {
  return {
    person: integer(mount.dataset.person),
    branch: mount.dataset.branch || null,
    generations: integer(mount.dataset.generations),
  };
}

/** Les éléments [data-role] du titre et des réglages de la lignée. */
export function lineageUi(role) {
  return {
    title: role("title"),
    dates: role("dates"),
    lineage: role("lineage"),
    branch: role("branch"),
    generations: role("generations"),
    generationsValue: role("generations-value"),
    clear: role("clear"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    toggle: role("toggle"),
    toggleName: role("toggle-name"),
  };
}

/** L'adresse de la page pour une lignée ; `add(params)` y ajoute les réglages de la page. */
export function lineageUrl(config, { person, branch, generations }, add) {
  const params = new URLSearchParams();
  if (person !== null) {
    if (branch !== null) params.set("branche", branch);
    if (generations !== null) params.set("generations", generations);
  }
  add(params);
  const url = person === null ? config.wholeUrl : urlFor(config.pageUrl, person);
  return withQuery(url, params);
}

/** Les paramètres de l'API de la carte pour une lignée. */
export function lineageQuery(config, { person, branch, generations }) {
  if (person === null) return {};
  return {
    personne: person,
    branche: branch,
    generations: generations ?? config.allGenerations,
    profondeur: true,
  };
}

/**
 * Le titre et les réglages de la lignée. `page` : « Carte », « Migrations ». Renvoie
 * { show(data, state) (`data` : la réponse de l'API, null en cas d'erreur),
 * remember(person) (son nom, pour une carte sans événement localisé) }.
 */
export function createLineageHeader(mount, ui, page) {
  const setTitle = titleWriter();
  // Noms connus des personnes choisies.
  const names = new Map();
  const start = integer(mount.dataset.person);
  if (start !== null) names.set(start, mount.dataset.personName);

  function show(data, state) {
    const root = data?.persons.find((person) => person.id === state.person);
    // Une personne sans aucun événement localisé n'est pas dans la réponse : son nom
    // reste celui que la page ou la recherche a déjà donné.
    const name = root?.display_name ?? (state.person !== null ? names.get(state.person) : null);
    if (root) names.set(root.id, root.display_name);
    if (ui.title) ui.title.textContent = name ?? page;
    // Sans événement localisé, la personne n'est pas dans la réponse : pas de dates.
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    if (ui.toggleName) ui.toggleName.textContent = name ?? "";
    setTitle(name ? `${page} · ${name}` : page);
    if (ui.lineage) ui.lineage.hidden = state.person === null;
    if (ui.branch) ui.branch.value = state.branch ?? "";
    if (ui.generations && data?.filter) {
      showDepthSlider(ui.generations, ui.generationsValue, {
        setting: state.generations,
        known: data.filter.depth,
        all: "toutes",
      });
    }
  }

  return { show, remember: (person) => names.set(person.id, person.display_name) };
}

/**
 * Branche les réglages de la lignée et la croix qui revient à tous les lieux :
 * `change(changements)`, `openBox` (voir shared/box.js).
 */
export function bindLineage(ui, change, openBox) {
  ui.branch?.addEventListener("change", () => change({ branch: ui.branch.value || null }));
  bindDepthSlider(ui.generations, ui.generationsValue, "toutes", (generations) =>
    change({ generations }),
  );
  ui.clear?.querySelector("button")?.addEventListener("click", () => {
    change({ person: null });
    openBox(true);
    ui.searchInput?.focus();
  });
}
