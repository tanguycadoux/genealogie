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
 *
 * Une personne peut aussi être désignée dans l'affichage : le bouton « viser » d'une des
 * deux places l'attend, et l'affichage passe chaque personne cliquée à `take`.
 * Renvoie { set, pick, take, open, close, isOpen, state, result }, ou null sans le
 * balisage.
 */
export function createKinshipTool(find, config, { onChange, onState, onSelect }) {
  const root = find("kinship");
  if (!root || !config.kinship) return null;
  const ui = {
    line: find("kinship-line"),
    sentence: find("kinship-sentence"),
    actions: find("kinship-actions"),
    change: find("kinship-change"),
    remove: find("kinship-remove"),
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
        aim: find(`kinship-${name}-aim`),
        hint: find(`kinship-${name}-hint`),
      },
    ]),
  );

  let state = { de: null, a: null };
  let result = null;
  let request = null;
  // Vrai quand la recherche de la seconde personne est rouverte pour en changer.
  let changing = false;
  // La place qui attend une personne désignée dans l'affichage, ou null.
  let aiming = null;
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
    ui.line.hidden = !text;
  }

  function showSlots() {
    for (const name of SLOTS) {
      const slot = slots[name];
      const id = state[name];
      const open = name === "a" && changing;
      slot.searchForm.hidden = id !== null && !open;
      if (!slot.chosen) {
        // La recherche seule : son libellé disparaît avec elle.
        slot.searchForm.parentElement.hidden = slot.searchForm.hidden;
        continue;
      }
      slot.chosen.hidden = id === null;
      slot.name.textContent = id === null ? "" : (known.get(id)?.display_name ?? "…");
    }
    ui.actions.hidden = state.a === null;
    ui.change?.setAttribute("aria-expanded", String(changing));
  }

  /** Le nom cliquable d'une personne du chemin. */
  function chainButton(id) {
    const person = known.get(id);
    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "rounded-lg px-1 text-left font-medium text-primary hover:bg-surface-container-high focus-visible:outline-2 focus-visible:outline-primary";
    button.textContent = person.display_name;
    button.addEventListener("click", () => onSelect?.(person));
    return button;
  }

  function showChain() {
    const items = result.chain.map((step) => {
      const li = document.createElement("li");
      li.className = "flex flex-wrap items-baseline gap-x-1 px-1 py-1";
      step.persons.forEach((id, index) => {
        if (index) li.append("et");
        li.append(chainButton(id));
      });
      if (step.relation) {
        const relation = document.createElement("span");
        relation.className = "text-sm text-on-surface-variant";
        relation.textContent = step.relation;
        li.append(relation);
      }
      return li;
    });
    ui.chain.replaceChildren(...items);
  }

  /** Attend une personne de l'affichage pour la place `name` ; null : n'attend plus. */
  function aim(name) {
    aiming = name;
    for (const slot of SLOTS) {
      slots[slot].aim?.setAttribute("aria-pressed", String(slot === name));
      if (slots[slot].hint) slots[slot].hint.hidden = slot !== name;
    }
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
        // La première personne manque : la seconde est tout de même nommée.
        if (a) setSentence(known.get(a).display_name);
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
    aim(null);
    changing = false;
    if (de !== null || a !== null) root.hidden = false;
    if (de === state.de && a === state.a) {
      showSlots();
      return;
    }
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
    aim(null);
    changing = false;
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

  /** Une personne cliquée dans l'affichage : vrai si une place l'attendait. */
  function take(person) {
    if (aiming === null) return false;
    known.set(person.id, person);
    set({ ...state, [aiming]: person.id }, { notify: true });
    return true;
  }

  for (const name of SLOTS) {
    const slot = slots[name];
    slot.aim?.addEventListener("click", () => aim(aiming === name ? null : name));
    setUpSearch(config, slot, (person) => {
      known.set(person.id, person);
      set({ ...state, [name]: person.id }, { notify: true });
    });
    slot.clear?.addEventListener("click", () => {
      set({ ...state, [name]: null }, { notify: true });
      slot.searchInput.focus();
    });
  }
  /** Rouvre (ou referme) la recherche de la seconde personne, le lien restant affiché. */
  function setChanging(value) {
    changing = value;
    aim(null);
    showSlots();
    if (changing) slots.a.searchInput.focus();
  }

  ui.close?.addEventListener("click", () => close());
  ui.change?.addEventListener("click", () => setChanging(!changing));
  ui.remove?.addEventListener("click", () => {
    set({ ...state, a: null }, { notify: true });
    slots.a.searchInput.focus();
  });
  ui.swap?.addEventListener("click", () => set({ de: state.a, a: state.de }, { notify: true }));
  // Échap ferme l'outil (la liste d'une recherche ouverte se ferme d'abord, seule).
  // En phase de capture : avant que la recherche ne ferme sa liste.
  root.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      if (aiming !== null) {
        event.stopPropagation();
        aim(null);
        return;
      }
      const list = event.target.closest("form")?.querySelector("ul");
      if (list && !list.hidden) return;
      if (changing) {
        event.stopPropagation();
        setChanging(false);
        ui.change.focus();
      } else close();
    },
    true,
  );

  return {
    set,
    pick,
    take,
    isAiming: () => aiming !== null,
    open,
    close,
    isOpen: () => !root.hidden,
    state: () => ({ ...state }),
    result: () => result,
  };
}

/** Rend à l'outil les deux personnes d'une entrée de l'historique (précédent, suivant). */
export function restoreKinship(tool, { de, a }) {
  if (!tool) return;
  if (de === null && a === null) tool.close();
  else tool.set({ de, a });
}
