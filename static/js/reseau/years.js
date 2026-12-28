// Le temps dans le graphe en réseau : l'année en cours est au centre du plan (l'origine),
// et chaque personne est à une distance proportionnelle aux années écoulées depuis sa
// naissance. Ce module donne à chaque nœud cette distance, et une place de départ sur
// son cercle. Aucune dépendance : fonctions pures, comme graph.js.

/** Longueur d'une année, en unités du dessin. */
export const YEAR_LENGTH = 4;
/** Écart supposé entre un parent et son enfant, pour estimer une naissance inconnue. */
const GENERATION = 30;
/** Durée de vie supposée, quand seul le décès est connu. */
const LIFESPAN = 60;
/** Longueur d'arc prévue au départ pour chaque extrémité de branche. */
const ARC = 120;
/** Une union est en deçà de ses partenaires, du côté de leurs enfants. */
const UNION_GAP = 25;

const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;

/** Distance au centre d'une année ; une année à venir est au centre. */
export function radiusOf(year, currentYear) {
  return Math.max(0, currentYear - year) * YEAR_LENGTH;
}

/** Année d'une date du contrat, au milieu de ses bornes ; null si elle n'en a pas. */
function yearOf(date) {
  const bounds = [date?.min, date?.max].filter(Boolean).map((bound) => Number.parseInt(bound, 10));
  return bounds.length ? mean(bounds) : null;
}

/**
 * Donne à chaque nœud sa distance au centre (`radius`). Une naissance inconnue est
 * estimée d'après les proches (conjoint : même année ; parent ou enfant : une génération
 * d'écart), de proche en proche, sinon d'après le décès ; une personne sans aucun repère
 * est au-delà du dernier cercle. Une union est juste en deçà de ses
 * partenaires, du côté de leurs enfants.
 */
export function setRadii(nodes, links, currentYear) {
  const persons = nodes.filter((node) => node.type === "person");
  const unions = nodes.filter((node) => node.type === "union");
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const families = new Map(unions.map((union) => [union.id, { partners: [], children: [] }]));
  for (const link of links) {
    if (link.type === "partner") families.get(link.target).partners.push(byId.get(link.source));
    else families.get(link.source).children.push(byId.get(link.target));
  }

  const years = new Map(); // nœud de personne → année de naissance, connue ou estimée
  for (const node of persons) {
    const year = yearOf(node.person.birth?.date);
    if (year !== null) years.set(node, year);
  }
  const known = (list) => list.filter((node) => years.has(node)).map((node) => years.get(node));
  /** Année des partenaires d'une union, d'après eux et leurs enfants ; null sans repère. */
  function partnersYear({ partners, children }) {
    const hints = [...known(partners), ...known(children).map((year) => year - GENERATION)];
    return hints.length ? mean(hints) : null;
  }
  function estimate() {
    for (;;) {
      const hints = new Map();
      const hint = (node, year) => {
        if (!years.has(node)) hints.set(node, [...(hints.get(node) ?? []), year]);
      };
      for (const family of families.values()) {
        const year = partnersYear(family);
        if (year === null) continue;
        const siblings = known(family.children);
        for (const node of family.partners) hint(node, year);
        for (const node of family.children) {
          hint(node, siblings.length ? mean(siblings) : year + GENERATION);
        }
      }
      if (!hints.size) return;
      for (const [node, values] of hints) years.set(node, mean(values));
    }
  }
  estimate();
  for (const node of persons) {
    const death = yearOf(node.person.death?.date);
    if (!years.has(node) && death !== null) years.set(node, death - LIFESPAN);
  }
  estimate();

  const oldest = Math.min(currentYear, ...years.values());
  for (const node of persons) {
    node.radius = radiusOf(years.get(node) ?? oldest - GENERATION, currentYear);
  }
  for (const union of unions) {
    const family = families.get(union.id);
    const year = partnersYear({ partners: family.partners, children: [] }) ?? partnersYear(family);
    union.radius = Math.max(0, radiusOf(year ?? oldest - GENERATION, currentYear) - UNION_GAP);
  }
}

/** Place un nœud sur son cercle, dans la direction `angle` (radians). */
function place(node, angle) {
  node.x = node.radius * Math.cos(angle);
  node.y = node.radius * Math.sin(angle);
}

/**
 * Donne une place de départ, sur son cercle, à chaque nœud qui n'en a pas :
 * - près de ses voisins déjà placés, de proche en proche (un nouveau venu n'arrive pas
 *   de l'autre bout du plan) ;
 * - une famille dont personne n'est placé se répartit autour du centre : chaque branche
 *   reçoit un secteur, à la mesure de son nombre d'extrémités, si bien que les branches ne
 *   se mêlent pas. Le parcours part de la personne centrale, sinon de la plus jeune.
 */
export function seed(nodes, links) {
  const neighbours = new Map(nodes.map((node) => [node, []]));
  const byId = new Map(nodes.map((node) => [node.id, node]));
  for (const link of links) {
    const [source, target] = [byId.get(link.source), byId.get(link.target)];
    neighbours.get(source).push(target);
    neighbours.get(target).push(source);
  }

  const queue = nodes.filter((node) => node.x !== undefined);
  let index = 0;
  for (let i = 0; i < queue.length; i++) {
    for (const node of neighbours.get(queue[i])) {
      if (node.x !== undefined) continue;
      const around = neighbours.get(node).filter((other) => other.x !== undefined);
      // Un petit décalage, différent pour chacun (angle d'or : bien réparti, sans hasard),
      // évite deux nœuds au même point.
      const shift = (30 * Math.cos(index++ * 2.399963)) / Math.max(node.radius, 30);
      const x = mean(around.map((other) => other.x));
      const y = mean(around.map((other) => other.y));
      place(node, Math.atan2(y, x) + shift);
      queue.push(node);
    }
  }

  // Les familles sans aucune place : un parcours en largeur chacune.
  const starts = nodes
    .filter((node) => node.x === undefined && node.type === "person")
    .sort((a, b) => Number(b.root) - Number(a.root) || a.radius - b.radius);
  const seen = new Set();
  const families = [];
  for (const start of starts) {
    if (seen.has(start)) continue;
    seen.add(start);
    const order = [start];
    const branches = new Map();
    for (let i = 0; i < order.length; i++) {
      const next = neighbours.get(order[i]).filter((node) => !seen.has(node));
      for (const node of next) seen.add(node);
      branches.set(order[i], next);
      order.push(...next);
    }
    // Nombre d'extrémités de chaque branche, des plus lointaines vers le départ.
    const ends = new Map();
    for (const node of [...order].reverse()) {
      const next = branches.get(node);
      ends.set(node, next.length ? next.reduce((sum, other) => sum + ends.get(other), 0) : 1);
    }
    const radius = Math.max(ARC, mean(order.map((node) => node.radius)));
    const span = Math.min(2 * Math.PI, (ends.get(start) * ARC) / radius);
    families.push({ start, order, branches, ends, span });
  }

  // Les familles se partagent le cercle, à partir du haut.
  const total = families.reduce((sum, family) => sum + family.span, 0);
  const scale = Math.min(1, (2 * Math.PI) / total);
  let from = -Math.PI / 2 - (total * scale) / 2;
  for (const { start, order, branches, ends, span } of families) {
    const sectors = new Map([[start, [from, span * scale]]]);
    from += span * scale;
    for (const node of order) {
      let [begin, width] = sectors.get(node);
      place(node, begin + width / 2);
      for (const next of branches.get(node)) {
        const share = (width * ends.get(next)) / ends.get(node);
        sectors.set(next, [begin, share]);
        begin += share;
      }
    }
  }
}
