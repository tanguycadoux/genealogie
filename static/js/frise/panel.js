// Panneau de la frise : le résumé de la personne sélectionnée (identité, événements,
// place dans la descendance, remarques sur ses dates) et ses actions : centrer la frise
// sur elle, ouvrir sa fiche, voir son arbre ou son réseau.
//
// Le balisage est dans la page (apps/core/templates/core/timeline.html).

import { urlFor } from "../shared/api.js";
import { eventLine, sexLabel } from "../shared/people.js";
import { dateNotes } from "./notes.js";

function generationLabel(generation) {
  const count = Math.abs(generation);
  if (!count) return "personne centrale";
  return `${count} génération${count > 1 ? "s" : ""} ${generation > 0 ? "avant" : "après"} la personne centrale`;
}

/** Branche le panneau. Rappels : `onCenter(person)`, `onClose()`, `onKinship(person)`. */
export function createPanel(find, config, { onCenter, onClose, onKinship }) {
  const root = find("panel");
  if (!root) return null;
  const ui = {
    name: find("panel-name"),
    sex: find("panel-sex"),
    events: find("panel-events"),
    place: find("panel-place"),
    close: find("panel-close")?.querySelector("button"),
    center: find("panel-center")?.querySelector("button"),
    link: find("panel-link")?.querySelector("a"),
    map: find("panel-map")?.querySelector("a"),
    tree: find("panel-tree")?.querySelector("a"),
    network: find("panel-network")?.querySelector("a"),
    kinship: find("panel-kinship")?.querySelector("button"),
  };
  let current = null;
  ui.close?.addEventListener("click", () => onClose());
  ui.center?.addEventListener("click", () => current && onCenter(current));
  ui.kinship?.addEventListener("click", () => current && onKinship(current));

  function paragraphs(lines) {
    return lines.map((text) => {
      const p = document.createElement("p");
      p.textContent = text;
      return p;
    });
  }

  /** Tous les événements connus de la personne, ses mariages compris. */
  function eventLines(person, data) {
    const main = [person.birth, person.death];
    // Conjoint dont les événements ne sont pas fournis : naissance et décès du résumé.
    const events = person.events.length ? [...person.events] : main.filter(Boolean);
    for (const union of data.unions) {
      if (union.partners.includes(person.id)) events.push(...union.events);
    }
    events.sort((a, b) => (a.date?.sort ?? Infinity) - (b.date?.sort ?? Infinity));
    return events.map((event) => {
      const line = eventLine(event);
      return event.description ? `${line} (${event.description})` : line;
    });
  }

  /** Ouvre le panneau pour `person` (TimelinePerson) ; `data` : la réponse de l'API. */
  function show(person, data, { places, focus }) {
    current = person;
    root.removeAttribute("data-blank");
    const central = person.id === data.root;
    ui.name.textContent = person.display_name;
    if (ui.sex) ui.sex.textContent = sexLabel(person.sex);
    if (ui.events) {
      const lines = eventLines(person, data);
      ui.events.replaceChildren(...paragraphs(lines.length ? lines : ["Aucun événement connu"]));
    }
    if (ui.place) {
      const where = person.generations.length
        ? person.generations.map(generationLabel).join(", ")
        : "conjoint ou conjointe d'une personne de la lignée";
      const lines = [`${where.charAt(0).toUpperCase()}${where.slice(1)}.`];
      if (places > 1) lines.push(`Implexe : elle figure à ${places} places de la frise, toutes encadrées.`);
      lines.push(...dateNotes(person).map((note) => `${note}.`));
      ui.place.replaceChildren(...paragraphs(lines));
    }
    if (ui.link) ui.link.href = urlFor(config.personUrl, person.id);
    if (ui.map && config.mapUrl) ui.map.href = urlFor(config.mapUrl, person.id);
    if (ui.tree) ui.tree.href = urlFor(config.treeUrl, person.id);
    if (ui.network) ui.network.href = urlFor(config.networkUrl, person.id);
    if (ui.center) ui.center.disabled = central;
    root.hidden = false;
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

  return { show, showBlank, hide };
}
