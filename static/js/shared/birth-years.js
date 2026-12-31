// Année de naissance de chaque personne, connue ou estimée : le réseau et l'éventail des
// ancêtres s'en servent pour placer les personnes dans le temps. Aucune dépendance.

/** Écart supposé entre un parent et son enfant, pour estimer une naissance inconnue. */
export const GENERATION = 30;
/** Durée de vie supposée, quand seul le décès est connu. */
const LIFESPAN = 60;

export const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;

/** Année d'une date du contrat, au milieu de ses bornes ; null si elle n'en a pas. */
function yearOf(date) {
  const bounds = [date?.min, date?.max].filter(Boolean).map((bound) => Number.parseInt(bound, 10));
  return bounds.length ? mean(bounds) : null;
}

/**
 * `persons` : des couples [clé, personne du contrat] ; `families` : des
 * { partners: [clés], children: [clés] }. Une naissance inconnue est estimée d'après les
 * proches (conjoint : même année ; parent ou enfant : une génération d'écart), de proche
 * en proche, sinon d'après le décès. Renvoie la Map clé → année (les personnes sans aucun
 * repère n'y sont pas) et `partnersYear(famille)`, l'année des partenaires d'une union.
 */
export function estimateBirthYears(persons, families) {
  const years = new Map();
  for (const [key, person] of persons) {
    const year = yearOf(person.birth?.date);
    if (year !== null) years.set(key, year);
  }
  const known = (list) => list.filter((key) => years.has(key)).map((key) => years.get(key));
  /** Année des partenaires d'une union, d'après eux et leurs enfants ; null sans repère. */
  function partnersYear({ partners, children }) {
    const hints = [...known(partners), ...known(children).map((year) => year - GENERATION)];
    return hints.length ? mean(hints) : null;
  }
  function estimate() {
    for (;;) {
      const hints = new Map();
      const hint = (key, year) => {
        if (!years.has(key)) hints.set(key, [...(hints.get(key) ?? []), year]);
      };
      for (const family of families) {
        const year = partnersYear(family);
        if (year === null) continue;
        const siblings = known(family.children);
        for (const key of family.partners) hint(key, year);
        for (const key of family.children) {
          hint(key, siblings.length ? mean(siblings) : year + GENERATION);
        }
      }
      if (!hints.size) return;
      for (const [key, values] of hints) years.set(key, mean(values));
    }
  }
  estimate();
  for (const [key, person] of persons) {
    const death = yearOf(person.death?.date);
    if (!years.has(key) && death !== null) years.set(key, death - LIFESPAN);
  }
  estimate();
  return { years, partnersYear };
}
