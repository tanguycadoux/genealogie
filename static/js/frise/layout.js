// Disposition de la frise : une colonne par barre de vie, de gauche à droite ; la
// position verticale est le temps (life.js). Aucune dépendance (ni D3, ni DOM).
//
// Descendance, de gauche à droite : une personne de la lignée, ses conjoints (dans
// l'ordre de leurs unions), puis ses enfants **du plus jeune au plus âgé**, chacun suivi
// de sa propre descendance. Le trait vers un enfant part de son parent, à la hauteur de
// sa naissance : les colonnes qu'il franchit sont celles de ses cadets, qui ne sont pas
// encore nés à cette hauteur. Les traits ne traversent donc pas les barres de la
// descendance (sauf dates incohérentes, ou conjoint plus âgé).
//
// Ascendance, à gauche de la personne centrale : ses parents sont dans les deux colonnes
// qui la précèdent, leurs propres parents juste avant eux, côté du père puis côté de la
// mère, comme un arbre dont les feuilles sont à gauche. L'axe vertical étant le temps,
// les ascendants sont plus haut que leurs enfants sans autre règle.
//
// Implexe (comme l'arbre) : une barre par place ; les proches d'une personne ne sont
// dessinés qu'à sa place la plus proche de la personne centrale, les autres sont des
// renvois.

import { anchors, bounds, lifeBar, today } from "./life.js";

/** Année d'un événement d'union (la plus petite borne connue), ou null. */
function eventYear(event) {
  const known = bounds(event?.date);
  return known ? (known.min ?? known.max) : null;
}

/**
 * Dispose la réponse de GET /api/v1/frise/{id}. `partners` : donner une barre aux
 * conjoints des descendants (les parents des ascendants en ont toujours une). Renvoie
 * { bars, childLinks, unionLinks, columns, rootColumn, minYear, maxYear, undatable } ;
 * les x sont des numéros de colonne.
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

  const parentsOf = new Map();
  for (const filiation of data.filiations) {
    if (!parentsOf.has(filiation.child)) parentsOf.set(filiation.child, []);
    parentsOf.get(filiation.child).push(filiation);
  }
  const unionById = new Map(data.unions.map((union) => [union.id, union]));

  const bars = [];
  const childLinks = [];
  const unionLinks = [];
  const expandedPeople = new Set();
  const expandedParents = new Set();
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
    // La place la plus proche de la personne centrale est celle qui montre la descendance.
    const below = person.generations.filter((generation) => generation <= 0);
    const closest = below.length ? -Math.max(...below) : null;
    if (expandedPeople.has(id) || closest !== depth) return bar;
    expandedPeople.add(id);
    bar.main = true;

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
      childLinks.push({ parent: bar, other: partnerBar, child, union: filiation.union, kind: filiation.kind });
    }
    return bar;
  }

  /**
   * Les ascendants de `id` (parents, puis leurs propres parents), à placer avant lui.
   * Renvoie les traits vers `id` : il reste à les rattacher à sa barre, qui n'existe pas
   * encore.
   */
  function visitParents(id, depth) {
    const pending = [];
    for (const filiation of parentsOf.get(id) ?? []) {
      const union = unionById.get(filiation.union);
      const parents = union.partners.filter((partner) => partner !== null);
      const placed = [];
      for (const parent of parents) {
        const generations = persons.get(parent).generations.filter((generation) => generation > 0);
        // Leurs propres parents, plus à gauche, seulement à leur place la plus proche.
        const own = !expandedParents.has(parent) && Math.min(...generations) === depth;
        if (own) expandedParents.add(parent);
        placed.push({ parent, own, links: own ? visitParents(parent, depth + 1) : [] });
      }
      const parentBars = [];
      for (const { parent, links, own } of placed) {
        const bar = addBar(parent, "ancestor");
        bar.main = own;
        for (const link of links) link.child = bar;
        childLinks.push(...links);
        parentBars.push(bar);
      }
      if (parentBars.length === 2) {
        const married = eventYear(union.marriage);
        unionLinks.push({
          union,
          from: parentBars[0],
          to: parentBars[1],
          year: married ?? Math.max(parentBars[0].top, parentBars[1].top),
          dated: married !== null,
        });
      }
      if (!parentBars.length) continue;
      pending.push({
        parent: parentBars[0],
        other: parentBars[1] ?? null,
        child: null,
        union: union.id,
        kind: filiation.kind,
      });
    }
    return pending;
  }

  const rootLinks = visitParents(data.root, 1);
  const rootBar = visit(data.root, 0, "root");
  for (const link of rootLinks) link.child = rootBar;
  childLinks.push(...rootLinks);

  const places = new Map();
  for (const bar of bars) places.set(bar.person.id, (places.get(bar.person.id) ?? 0) + 1);
  // Renvoi : une place autre que celle où la personne montre ses proches (à défaut,
  // sa première place).
  const hasMain = new Set(bars.filter((bar) => bar.main).map((bar) => bar.person.id));
  for (const bar of bars) {
    bar.places = places.get(bar.person.id);
    if (!bar.main && !hasMain.has(bar.person.id)) {
      bar.main = true;
      hasMain.add(bar.person.id);
    }
    bar.repeat = !bar.main;
  }

  return {
    bars,
    childLinks,
    unionLinks,
    columns: bars.length,
    rootColumn: rootBar.column,
    minYear: Math.min(...bars.map((bar) => bar.top)),
    // Jamais après aujourd'hui : on ne peut pas faire défiler la frise vers le futur.
    maxYear: Math.min(today(), Math.max(...bars.map((bar) => bar.bottom))),
    undatable,
  };
}
