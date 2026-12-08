// Disposition de la frise : une colonne par barre de vie, de gauche à droite ; la
// position verticale est le temps (life.js). Aucune dépendance (ni D3, ni DOM).
//
// Ordre des colonnes (parcours en profondeur) : une personne de la lignée, ses conjoints
// (dans l'ordre de leurs unions), puis ses enfants **du plus jeune au plus âgé**, chacun
// suivi de sa propre descendance. Le trait vers un enfant part de son parent, à la
// hauteur de sa naissance : les colonnes qu'il franchit sont celles de ses cadets, qui
// ne sont pas encore nés à cette hauteur. Les traits ne traversent donc pas les barres
// de la descendance (sauf dates incohérentes, ou conjoint plus âgé).
//
// Implexe (comme l'arbre) : une barre par place ; la descendance d'une personne n'est
// dessinée qu'à sa place la plus proche de l'ancêtre, les autres sont des renvois.

import { anchors, bounds, lifeBar } from "./life.js";

/** Année d'un événement d'union (la plus petite borne connue), ou null. */
function eventYear(event) {
  const known = bounds(event?.date);
  return known ? (known.min ?? known.max) : null;
}

/**
 * Dispose la réponse de GET /api/v1/frise/{id}. `partners` : donner une barre aux
 * conjoints. Renvoie { bars, childLinks, unionLinks, columns, minYear, maxYear,
 * undatable } ; les x sont des numéros de colonne.
 */
export function layoutTimeline(data, { partners: showPartners }) {
  const persons = new Map(data.persons.map((person) => [person.id, person]));
  const { years, estimated, undatable } = anchors(data);
  const unionsOf = new Map();
  for (const union of data.unions) {
    for (const id of union.partners) {
      if (id === null) continue;
      if (!unionsOf.has(id)) unionsOf.set(id, []);
      unionsOf.get(id).push(union);
    }
  }
  const childrenOf = new Map();
  for (const filiation of data.filiations) {
    if (!childrenOf.has(filiation.union)) childrenOf.set(filiation.union, []);
    childrenOf.get(filiation.union).push(filiation);
  }

  /** Années datées où une personne est attestée : ses mariages et ses enfants. */
  function witnessed(id) {
    const found = [];
    for (const union of unionsOf.get(id) ?? []) {
      found.push(eventYear(union.marriage));
      for (const { child, kind } of childrenOf.get(union.id) ?? []) {
        if (kind === "biological") found.push(eventYear(persons.get(child).birth));
      }
    }
    return found.filter((year) => year !== null);
  }

  const bars = [];
  const childLinks = [];
  const unionLinks = [];
  const expandedPeople = new Set();
  const expandedUnions = new Set();

  function addBar(id, role) {
    const person = persons.get(id);
    const bar = {
      key: bars.length,
      column: bars.length,
      person,
      role,
      ...lifeBar(person, years.get(id), estimated.has(id), witnessed(id)),
    };
    bars.push(bar);
    return bar;
  }

  /** Année d'une union, pour l'ordre : mariage, sinon premier enfant. */
  function unionYear(union) {
    const births = (childrenOf.get(union.id) ?? []).map(({ child }) => years.get(child));
    return eventYear(union.marriage) ?? (births.length ? Math.min(...births) : Infinity);
  }

  function visit(id, depth, role) {
    const bar = addBar(id, role);
    const person = bar.person;
    // La place la plus proche de l'ancêtre est celle qui montre la descendance.
    const closest = person.generations.length ? -Math.max(...person.generations) : null;
    if (expandedPeople.has(id) || closest !== depth) return bar;
    expandedPeople.add(id);

    const unions = [...(unionsOf.get(id) ?? [])].sort((a, b) => unionYear(a) - unionYear(b) || a.id - b.id);
    const children = [];
    for (const union of unions) {
      const other = union.partners.find((partner) => partner !== id) ?? null;
      const partnerBar = showPartners && other !== null ? addBar(other, "partner") : null;
      const links = childrenOf.get(union.id) ?? [];
      if (partnerBar) {
        const married = eventYear(union.marriage);
        const first = links.length ? Math.min(...links.map(({ child }) => years.get(child))) : null;
        unionLinks.push({
          union,
          from: bar,
          to: partnerBar,
          // Sans date de mariage : à la naissance du premier enfant, sinon en haut de la
          // barre la plus basse ; trait en tirets, la date de l'union étant inconnue.
          year: married ?? first ?? Math.max(bar.top, partnerBar.top),
          dated: married !== null,
        });
      }
      if (expandedUnions.has(union.id)) continue;
      expandedUnions.add(union.id);
      for (const filiation of links) children.push({ filiation, partnerBar });
    }
    // Du plus jeune au plus âgé (voir en tête de module).
    children.sort((a, b) => years.get(b.filiation.child) - years.get(a.filiation.child) || b.filiation.child - a.filiation.child);
    for (const { filiation, partnerBar } of children) {
      const child = visit(filiation.child, depth + 1, "descendant");
      childLinks.push({ parent: bar, other: partnerBar, child, kind: filiation.kind });
    }
    return bar;
  }

  visit(data.root, 0, "root");

  const places = new Map();
  for (const bar of bars) places.set(bar.person.id, (places.get(bar.person.id) ?? 0) + 1);
  const seen = new Set();
  for (const bar of bars) {
    bar.places = places.get(bar.person.id);
    // Renvoi : une autre place d'une personne déjà dessinée.
    bar.repeat = seen.has(bar.person.id);
    seen.add(bar.person.id);
  }

  return {
    bars,
    childLinks,
    unionLinks,
    columns: bars.length,
    minYear: Math.min(...bars.map((bar) => bar.top)),
    maxYear: Math.max(...bars.map((bar) => bar.bottom)),
    undatable,
  };
}
