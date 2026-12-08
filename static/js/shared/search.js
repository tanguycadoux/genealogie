// Recherche d'une personne par le nom (GET /api/v1/personnes?q=), commune aux
// affichages qui se centrent sur une personne (graphe en réseau, arbre…).
//
// Module partagé : il n'importe aucun affichage. Le balisage (formulaire, champ, liste
// des résultats) est dans la page ; ce module le branche.

import { ApiError, getJSON } from "./api.js";
import { lifeDates } from "./people.js";

/** Nombre de résultats montrés par la recherche. */
const SEARCH_LIMIT = 10;

/**
 * Branche la recherche : `config.search` est l'URL de l'API, `ui.searchForm`,
 * `ui.searchInput` et `ui.searchResults` le formulaire, son champ et la liste des
 * résultats (rien n'est fait s'il en manque un). `choose(person)` reçoit la personne
 * choisie (résumé du contrat : PersonSummary).
 */
export function setUpSearch(config, ui, choose) {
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
