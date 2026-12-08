// Ce que la frise dit des dates d'une personne, en mots : pour les étiquettes,
// l'info-bulle et le panneau. Aucune dépendance au DOM.

import { shortDate } from "../shared/people.js";

/** Années sous le nom : « 1850 – 1920 », « b. 1850 – inh. v. 1920 », « sans date ». */
export function yearsLabel(person) {
  const part = (event, prefix) => {
    if (!event) return "";
    return `${prefix[event.kind] ?? ""}${shortDate(event.date) || "?"}`;
  };
  const born = part(person.birth, { baptism: "b. " });
  const died = part(person.death, { burial: "inh. " });
  if (!born && !died) return "sans date";
  return `${born} – ${died}`.trim();
}

/** Remarques sur ce qui manque ou qui est approché dans les dates de vie. */
export function dateNotes(person) {
  const notes = [];
  for (const [event, name] of [[person.birth, "naissance"], [person.death, "décès"]]) {
    if (event?.date && !event.date.interpreted) {
      notes.push(`Date de ${name} non interprétée : elle n'est pas placée sur l'axe`);
    }
  }
  if (person.birth?.kind === "baptism") notes.push("Naissance inconnue : la barre part du baptême");
  if (person.death?.kind === "burial") notes.push("Décès inconnu : la barre finit à l'inhumation");
  if (!person.death) notes.push("Aucun décès connu : considérée comme en vie");
  return notes;
}
