// Outil « lien de parenté » (#65), commun aux affichages : on choisit deux personnes, par
// la recherche ou depuis l'affichage, et l'outil dit leur lien (GET
// /api/v1/parente/{id}/{autre}). L'affichage reçoit le chemin et le montre à sa façon.
//
// Module partagé : il n'importe aucun affichage. Le balisage est dans la page
// (core/includes/kinship.html) ; ce module le remplit et y branche les événements.
//
// Les deux personnes sont gardées dans l'adresse (?de= et ?a=) par l'affichage, avec
// `readKinship` et `writeKinship`, pour partager le lien.

import { ApiError, getJSON, urlFor } from "./api.js";
import { setUpSearch } from "./search.js";

const SLOTS = ["de", "a"];

function positive(value) {
  const number = Number.parseInt(value ?? "", 10);
  return number > 0 ? number : null;
}

/** Les deux personnes d'une adresse : { de, a }, chacune un identifiant ou null. */
export function readKinship(search) {
  const params = new URLSearchParams(search);
  return { de: positive(params.get("de")), a: positive(params.get("a")) };
}

/** Ajoute les deux personnes aux paramètres d'une adresse (celles qui sont choisies). */
export function writeKinship(params, { de, a }) {
  if (de) params.set("de", de);
  if (a) params.set("a", a);
}

/**
 * Branche l'outil. `find(name)` trouve un élément [data-role=name] du point de montage ;
 * `config` : { kinship (gabarit d'URL avec {id} et {other}), person (URL de l'API d'une
 * personne, avec {id}), search (URL de la recherche) }. Rappels :
 * - `onChange(result)` : le lien affiché change (réponse de l'API, ou null) ;
 * - `onState({ de, a })` : les personnes choisies changent (à garder dans l'adresse) ;
 * - `onSelect(person)` : clic sur une personne du chemin.
 * Renvoie { set, pick, open, close, isOpen, state, result }, ou null sans le balisage.
 */
export function createKinshipTool(find, config, { onChange, onState, onSelect }) {
  const root = find("kinship");
  if (!root || !config.kinship) return null;
  const ui = {
    sentence: find("kinship-sentence"),
    result: find("kinship-result"),
    chain: find("kinship-chain"),
    close: find("kinship-close")?.querySelector("button"),
    swap: find("kinship-swap")?.querySelector("button"),
  };
  const slots = Object.fromEntries(
    SLOTS.map((name) => [
      name,
      {
        searchForm: find(`kinship-${name}-form`),
        searchInput: find(`kinship-${name}-input`),
        searchResults: find(`kinship-${name}-results`),
        chosen: find(`kinship-${name}-chosen`),
        name: find(`kinship-${name}-name`),
        clear: find(`kinship-${name}-clear`)?.querySelector("button"),
      },
    ]),
  );

  let state = { de: null, a: null };
  let result = null;
  let request = null;
  // Résumés connus des personnes choisies, pour écrire leur nom.
  const known = new Map();

  function setResult(value) {
    const changed = result !== value;
    result = value;
    if (changed) onChange(result);
  }

  function setSentence(text, isError = false) {
    ui.sentence.textContent = text;
    ui.sentence.classList.toggle("text-error", isError);
  }

  function showSlots() {
    for (const name of SLOTS) {
      const slot = slots[name];
      const id = state[name];
      slot.searchForm.hidden = id !== null;
      slot.chosen.hidden = id === null;
      slot.name.textContent = id === null ? "" : (known.get(id)?.display_name ?? "…");
    }
  }

  function showChain() {
    const items = result.chain.map((step) => {
      const person = known.get(step.person);
      const button = document.createElement("button");
      button.type = "button";
      button.className =
        "flex w-full flex-wrap items-baseline gap-x-2 rounded-lg px-2 py-1 text-left hover:bg-surface-container-high focus-visible:outline-2 focus-visible:outline-primary";
      const name = document.createElement("span");
      name.className = "font-medium text-primary";
      name.textContent = person.display_name;
      button.append(name);
      if (step.relation) {
        const relation = document.createElement("span");
        relation.className = "text-sm text-on-surface-variant";
        relation.textContent = step.relation;
        button.append(relation);
      }
      button.addEventListener("click", () => onSelect?.(person));
      const li = document.createElement("li");
      li.append(button);
      return li;
    });
    ui.chain.replaceChildren(...items);
  }

  /** Charge le résumé d'une personne seule choisie, pour son nom. */
  async function loadName(id, signal) {
    if (id === null || known.has(id)) return;
    known.set(id, await getJSON(urlFor(config.person, id), {}, { signal }));
  }

  async function load() {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const { de, a } = state;
    showSlots();
    ui.result.hidden = true;
    setResult(null);
    setSentence(de && a ? "Recherche du lien…" : "");
    try {
      if (!de || !a) {
        await Promise.all([loadName(de, signal), loadName(a, signal)]);
        showSlots();
        return;
      }
      const found = await getJSON(urlFor(config.kinship, de).replace("{other}", a), {}, { signal });
      for (const person of found.persons) known.set(person.id, person);
      // Sans lien, le chemin est vide : les deux personnes restent à nommer.
      await Promise.all([loadName(de, signal), loadName(a, signal)]);
      showSlots();
      setSentence(found.sentence);
      ui.result.hidden = false;
      result = found;
      showChain();
      onChange(result);
    } catch (error) {
      if (error.name === "AbortError") return;
      setSentence(error instanceof ApiError ? error.message : "Le lien n'a pas pu être calculé.", true);
      if (!(error instanceof ApiError)) console.error(error);
    }
  }

  /** Choisit les deux personnes (identifiants ou null) ; ouvre l'outil s'il y en a une. */
  function set({ de = null, a = null }, { notify = false } = {}) {
    if (de !== null || a !== null) root.hidden = false;
    if (de === state.de && a === state.a) return;
    state = { de, a };
    if (notify) onState?.({ ...state });
    load();
  }

  function open() {
    root.hidden = false;
    showSlots();
    slots[state.de === null ? "de" : "a"].searchInput.focus();
  }

  /** Ferme l'outil et oublie les deux personnes. */
  function close() {
    root.hidden = true;
    request?.abort();
    state = { de: null, a: null };
    setSentence("");
    ui.result.hidden = true;
    onState?.({ ...state });
    setResult(null);
  }

  /** Une personne choisie dans l'affichage : la première, puis la seconde. */
  function pick(person) {
    known.set(person.id, person);
    const next = state.de === null ? { ...state, de: person.id } : { ...state, a: person.id };
    set(next, { notify: true });
    if (next.a === null) slots.a.searchInput.focus();
  }

  for (const name of SLOTS) {
    const slot = slots[name];
    setUpSearch(config, slot, (person) => {
      known.set(person.id, person);
      set({ ...state, [name]: person.id }, { notify: true });
    });
    slot.clear?.addEventListener("click", () => {
      set({ ...state, [name]: null }, { notify: true });
      slot.searchInput.focus();
    });
  }
  ui.close?.addEventListener("click", () => close());
  ui.swap?.addEventListener("click", () => set({ de: state.a, a: state.de }, { notify: true }));
  // Échap ferme l'outil (la liste d'une recherche ouverte se ferme d'abord, seule).
  // En phase de capture : avant que la recherche ne ferme sa liste.
  root.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      const list = event.target.closest("form")?.querySelector("ul");
      if (!list || list.hidden) close();
    },
    true,
  );

  return {
    set,
    pick,
    open,
    close,
    isOpen: () => !root.hidden,
    state: () => ({ ...state }),
    result: () => result,
  };
}
