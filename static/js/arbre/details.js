// Ce que le panneau de la personne (shared/panel.js) a de propre à l'arbre et à
// l'éventail : sa place dans le dessin.

import { filiationLabel, siblingLabel } from "../shared/people.js";

/** « 1 génération au-dessus », « 2 générations au-dessous »… pour une génération du contrat. */
function generationLabel(generation) {
  if (generation === 0) return "génération de la personne centrale";
  const count = Math.abs(generation);
  const plural = count > 1 ? "s" : "";
  return `${count} génération${plural} ${generation > 0 ? "au-dessus" : "au-dessous"}`;
}

/**
 * Lignes sur la place de la personne dans l'arbre affiché (le `place` de createPanel).
 * `central` : c'est la personne centrale ; `places` : nombre de ses cartes ; `others` : ses
 * autres parents.
 */
export function placeLines(person, { central, places, others = [] }) {
  // Éventail : les parents qui n'y ont pas de place (adoption, par exemple).
  const extra = others.map(
    ({ person: parent, kind }) =>
      `Autre parent : ${parent.display_name} (filiation ${filiationLabel(kind)}).`,
  );
  if (central) return ["Personne centrale de l'arbre.", ...extra];
  const lines = [];
  const sibling = siblingLabel(person.sibling, person.sex);
  if (sibling) lines.push(`${sibling} de la personne centrale.`);
  else if (person.generations.length) {
    const where = person.generations.map(generationLabel).join(", ");
    lines.push(`${where.charAt(0).toUpperCase()}${where.slice(1)}.`);
  } else {
    lines.push("Conjoint ou conjointe d'une personne de la lignée.");
  }
  if (places > 1) {
    lines.push(
      `Implexe : elle figure à ${places} places de l'arbre, toutes encadrées. Ses ` +
        "ascendants et descendants ne sont dessinés qu'à l'une d'elles ; les autres " +
        "(bord en tirets) sont des renvois.",
    );
  } else if (person.implex) {
    lines.push("Implexe : elle est atteinte par plusieurs chemins.");
  }
  return [...lines, ...extra];
}
