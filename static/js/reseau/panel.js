// Panneau latéral du graphe en réseau : le résumé de la personne sélectionnée (identité,
// naissance, décès, proches présents dans le graphe), la portée du réseau proche mis en
// évidence, et ses actions : centrer le réseau sur elle, ouvrir sa fiche, voir son
// arbre ou sa frise.
//
// Le balisage du panneau est dans la page (éléments [data-role="panel…"], voir
// apps/core/templates/core/network.html) ; ce module le remplit et y branche les
// événements. Sur grand écran, il est à droite du graphe ; sur petit écran, en bas, par
// dessus (feuille) : c'est le gabarit qui en décide, par ses classes.

import { urlFor } from "../shared/api.js";
import { eventLine, filiationLabel, sexLabel, unionLabel } from "../shared/people.js";

/**
 * Branche le panneau. `find(name)` trouve un élément [data-role=name] du point de
 * montage. Rappels : `onSelect(person)` (un proche cliqué), `onCenter(person)`,
 * `onScope(scope)` (portée changée), `onClose()`, `onKinship(person)` (lien de parenté). Renvoie null s'il n'y a pas de panneau.
 */
export function createPanel(find, config, { onSelect, onCenter, onScope, onClose, onKinship }) {
  const root = find("panel");
  if (!root) return null;
  const ui = {
    name: find("panel-name"),
    sex: find("panel-sex"),
    events: find("panel-events"),
    relatives: find("panel-relatives"),
    more: find("panel-more"),
    close: find("panel-close")?.querySelector("button"),
    center: find("panel-center")?.querySelector("button"),
    link: find("panel-link")?.querySelector("a"),
    map: find("panel-map")?.querySelector("a"),
    tree: find("panel-tree")?.querySelector("a"),
    timeline: find("panel-timeline")?.querySelector("a"),
    kinship: find("panel-kinship")?.querySelector("button"),
    scope: find("scope"),
    scopeValue: find("scope-value"),
  };
  let current = null;

  ui.close?.addEventListener("click", () => onClose());
  ui.center?.addEventListener("click", () => current && onCenter(current));
  ui.kinship?.addEventListener("click", () => current && onKinship(current));
  ui.scope?.addEventListener("input", () => {
    if (ui.scopeValue) ui.scopeValue.textContent = ui.scope.value;
    onScope(Number(ui.scope.value));
  });

  /** Une rubrique de proches : un titre et une liste de boutons (chacun sélectionne). */
  function section(title, items, detail) {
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

  const filiation = (item) =>
    item.kind && item.kind !== "biological" ? `Filiation ${filiationLabel(item.kind)}` : "";

  /**
   * Ouvre (ou met à jour) le panneau pour `person`, avec ses proches (graph.relatives).
   * `expandable` : elle a des proches hors du graphe ; `central` : c'est la personne
   * centrale ; `focus` : donner le focus au titre du panneau.
   */
  function show(person, family, { expandable, central, focus }) {
    current = person;
    root.removeAttribute("data-blank");
    ui.name.textContent = person.display_name;
    if (ui.sex) ui.sex.textContent = sexLabel(person.sex);

    if (ui.events) {
      const rows = [eventLine(person.birth), eventLine(person.death)].filter(Boolean);
      ui.events.replaceChildren(
        ...(rows.length ? rows : ["Naissance et décès inconnus"]).map((text) => {
          const p = document.createElement("p");
          p.textContent = text;
          return p;
        }),
      );
    }

    if (ui.relatives) {
      const sections = [
        ["Parents", family.parents, filiation],
        ["Conjoints", family.partners, (item) => eventLine(item.union.marriage) ?? unionLabel(item.union)],
        ["Enfants", family.children, filiation],
        ["Frères et sœurs", family.siblings, () => ""],
      ]
        .filter(([, items]) => items.length)
        .map(([title, items, detail]) => section(title, items, detail));
      if (!sections.length) {
        const p = document.createElement("p");
        p.className = "text-sm text-on-surface-variant";
        p.textContent = "Aucun proche dans le graphe affiché.";
        sections.push(p);
      }
      ui.relatives.replaceChildren(...sections);
    }
    if (ui.more) ui.more.hidden = !expandable;
    if (ui.link) ui.link.href = urlFor(config.personUrl, person.id);
    if (ui.map && config.mapUrl) ui.map.href = urlFor(config.mapUrl, person.id);
    if (ui.tree && config.treeUrl) ui.tree.href = urlFor(config.treeUrl, person.id);
    if (ui.timeline && config.timelineUrl) ui.timeline.href = urlFor(config.timelineUrl, person.id);
    // Le réseau est déjà centré sur la personne centrale.
    if (ui.center) ui.center.disabled = central;

    root.hidden = false;
    // Le focus va au titre du panneau, pour qu'un lecteur d'écran l'annonce.
    if (focus) ui.name.focus();
  }

  /** La carte sans personne : il n'en reste que le lien de parenté. */
  function showBlank() {
    current = null;
    root.setAttribute("data-blank", "");
    root.hidden = false;
  }

  function hide() {
    current = null;
    root.hidden = true;
  }

  return {
    show,
    showBlank,
    hide,
    isOpen: () => !root.hidden,
    contains: (element) => root.contains(element),
    scope: () => Number(ui.scope?.value ?? 1),
  };
}
