// Ce que le panneau de la personne (shared/panel.js) a de propre au réseau : les proches
// présents dans le graphe, le signe qu'il y en a d'autres, et la portée du réseau proche
// mis en évidence.

import { eventLine, filiationLabel, unionLabel } from "../shared/people.js";

const filiation = (item) =>
  item.kind && item.kind !== "biological" ? `Filiation ${filiationLabel(item.kind)}` : "";

/** Une rubrique de proches : un titre et une liste de boutons (chacun sélectionne). */
function section(title, items, detail, onSelect) {
  const wrapper = document.createElement("section");
  wrapper.className = "flex flex-col gap-1";
  const heading = document.createElement("h3");
  heading.className = "text-sm font-medium text-on-surface-variant";
  heading.textContent = title;
  const list = document.createElement("ul");
  list.className = "flex flex-col";
  for (const item of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "flex w-full flex-col items-start rounded-lg px-2 py-1 text-left hover:bg-surface-container-high focus-visible:outline-2 focus-visible:outline-primary";
    const name = document.createElement("span");
    name.className = "font-medium text-primary";
    name.textContent = item.person.display_name;
    button.append(name);
    const extra = detail(item);
    if (extra) {
      const small = document.createElement("span");
      small.className = "text-sm text-on-surface-variant";
      small.textContent = extra;
      button.append(small);
    }
    button.addEventListener("click", () => onSelect(item.person));
    const li = document.createElement("li");
    li.append(button);
    list.append(li);
  }
  wrapper.append(heading, list);
  return wrapper;
}

/**
 * Le remplissage des proches (le `fill` de createPanel). `context` : { relatives
 * (graph.relatives), expandable (elle a des proches hors du graphe) }. `onSelect(person)` :
 * un proche cliqué.
 */
export function relativesFill(find, onSelect) {
  const list = find("panel-relatives");
  const more = find("panel-more");
  return (person, { relatives: family, expandable }) => {
    if (list) {
      const sections = [
        ["Parents", family.parents, filiation],
        ["Conjoints", family.partners, (item) => eventLine(item.union.marriage) ?? unionLabel(item.union)],
        ["Enfants", family.children, filiation],
        ["Frères et sœurs", family.siblings, () => ""],
      ]
        .filter(([, items]) => items.length)
        .map(([title, items, detail]) => section(title, items, detail, onSelect));
      if (!sections.length) {
        const p = document.createElement("p");
        p.className = "text-sm text-on-surface-variant";
        p.textContent = "Aucun proche dans le graphe affiché.";
        sections.push(p);
      }
      list.replaceChildren(...sections);
    }
    if (more) more.hidden = !expandable;
  };
}

/** Le curseur de portée : branche `onChange()` et renvoie la lecture de sa valeur. */
export function scopeSetting(find, onChange) {
  const input = find("scope");
  const output = find("scope-value");
  input?.addEventListener("input", () => {
    if (output) output.textContent = input.value;
    onChange();
  });
  return () => Number(input?.value ?? 1);
}
