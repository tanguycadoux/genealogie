// Ce que le panneau de la personne (shared/panel.js) a de propre à la frise : tous ses
// événements, sa place dans la descendance et les remarques sur ses dates.

import { eventLine } from "../shared/people.js";
import { dateNotes } from "./notes.js";

function generationLabel(generation) {
  const count = Math.abs(generation);
  if (!count) return "personne centrale";
  return `${count} génération${count > 1 ? "s" : ""} ${generation > 0 ? "avant" : "après"} la personne centrale`;
}

/** Tous les événements connus de la personne, ses mariages compris (`data` : la réponse). */
export function eventLines(person, { data }) {
  const main = [person.birth, person.death];
  // Conjoint dont les événements ne sont pas fournis : naissance et décès du résumé.
  const events = person.events.length ? [...person.events] : main.filter(Boolean);
  for (const union of data.unions) {
    if (union.partners.includes(person.id)) events.push(...union.events);
  }
  events.sort((a, b) => (a.date?.sort ?? Infinity) - (b.date?.sort ?? Infinity));
  const lines = events.map((event) => {
    const line = eventLine(event);
    return event.description ? `${line} (${event.description})` : line;
  });
  return lines.length ? lines : ["Aucun événement connu"];
}

/** Sa place dans la descendance et les remarques sur ses dates ; `places` : ses barres. */
export function placeLines(person, { places }) {
  const where = person.generations.length
    ? person.generations.map(generationLabel).join(", ")
    : "conjoint ou conjointe d'une personne de la lignée";
  const lines = [`${where.charAt(0).toUpperCase()}${where.slice(1)}.`];
  if (places > 1) lines.push(`Implexe : elle figure à ${places} places de la frise, toutes encadrées.`);
  lines.push(...dateNotes(person).map((note) => `${note}.`));
  return lines;
}
