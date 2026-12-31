// Disposition de l'arbre classique (#16) : du contrat JSON « Tree » (GET
// /api/v1/arbre/{id}) aux positions des cartes, des unions et des traits.
//
// Aucune dépendance (ni D3, ni DOM) : des fonctions pures, que l'on peut relire et
// essayer seules. Les positions sont calculées, jamais enregistrées : le même arbre
// donne toujours le même dessin.
//
// Principes :
// - une ligne par génération : la personne centrale sur la ligne 0, ses ascendants
//   au-dessus (+1 parents, +2 grands-parents…), ses descendants au-dessous ;
// - une union est un petit point entre les deux partenaires, sur leur ligne ; les
//   enfants en partent (trait vertical, barre horizontale, puis un trait par enfant).
//   Un parent seul (partenaire inconnu) : les enfants partent de sa carte ;
// - deux arbres « bien rangés » (à la Reingold-Tilford) qui partagent la personne
//   centrale : l'ascendance (chaque couple de parents centré au-dessus de son enfant,
//   le père à gauche, la mère à droite quand le sexe le dit) et la descendance (chaque
//   personne, ses conjoints à sa droite, ses enfants centrés sous leur union). Chaque
//   sous-arbre est rapproché du précédent autant que son contour (l'étendue occupée sur
//   chaque ligne) le permet. Les sous-arbres ne s'entremêlent jamais : aucun croisement
//   de traits, par construction ;
// - les remariages d'un ascendant : l'autre conjoint à côté de lui, du côté extérieur
//   (à gauche du père, à droite de la mère), sans ses propres ascendants ; ceux d'un
//   descendant : tous ses conjoints à sa droite, chaque union avec ses propres enfants
//   (demi-frères et sœurs rattachés à la bonne union) ;
// - la fratrie de la personne centrale (si l'API la donne) sur la ligne 0 : à gauche,
//   les enfants des unions placées à gauche (germains compris), à droite ceux des
//   unions placées à droite (autres unions de la mère), chacun relié à son union ;
// - implexe : une personne atteinte par plusieurs chemins n'est qu'une fois dans les
//   données, mais occupe une carte à chacune de ses places. Ses ascendants (ou ses
//   descendants) ne sont dessinés qu'une fois, à la place la plus proche de la personne
//   centrale ; ses autres cartes sont des « renvois » (`repeat`), et toutes portent le
//   nombre de places (`places`).

/** Largeur et hauteur d'une carte de personne, en unités du dessin. */
export const CARD_WIDTH = 120;
export const CARD_HEIGHT = 56;
/** Distance verticale entre deux générations (de centre à centre). */
export const ROW_HEIGHT = 130;
/** Espace horizontal minimal entre deux cartes voisines (une union s'y loge). */
const GAP = 24;
/** Distance entre les centres de deux cartes voisines (partenaires, fratrie). */
const SLOT = CARD_WIDTH + GAP;
/** Écart vertical entre deux barres d'enfants superposées (unions voisines). */
const BAR_STEP = 9;
/** Hauteur, au-dessus des cartes, du trait vers un conjoint non voisin (par rang). */
const LIFT = 10;

/** Ajoute `value` à la liste de `map` sous `key`. */
function push(map, key, value) {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

/** Clé de tri chronologique d'une date (null ou non interprétée : en dernier). */
function dateKey(date) {
  return date?.sort ?? Number.POSITIVE_INFINITY;
}

/**
 * Index des données de l'arbre : personnes, unions, enfants de chaque union, unions
 * dont chaque personne est issue, unions de chaque partenaire. Les enfants sont triés
 * par naissance, les unions par mariage (puis par identifiant).
 */
export function indexTree(tree) {
  const persons = new Map(tree.persons.map((person) => [person.id, person]));
  const unions = new Map(tree.unions.map((union) => [union.id, union]));
  const children = new Map();
  const parents = new Map();
  for (const filiation of tree.filiations) {
    if (!persons.has(filiation.child) || !unions.has(filiation.union)) continue;
    push(children, filiation.union, filiation);
    push(parents, filiation.child, filiation);
  }
  const birth = (id) => dateKey(persons.get(id)?.birth?.date);
  for (const list of children.values()) {
    list.sort((a, b) => birth(a.child) - birth(b.child) || a.child - b.child);
  }
  const partnerOf = new Map();
  for (const union of tree.unions) {
    for (const partner of new Set(union.partners)) {
      if (partner !== null && persons.has(partner)) push(partnerOf, partner, union);
    }
  }
  for (const list of partnerOf.values()) {
    list.sort((a, b) => dateKey(a.marriage?.date) - dateKey(b.marriage?.date) || a.id - b.id);
  }
  return {
    root: tree.root,
    persons,
    unions,
    childrenOf: (unionId) => children.get(unionId) ?? [],
    parentsOf: (personId) => parents.get(personId) ?? [],
    unionsOf: (personId) => partnerOf.get(personId) ?? [],
    birth,
  };
}

/** L'autre partenaire d'une union (null s'il est inconnu). */
function otherPartner(union, personId) {
  const [first, second] = union.partners;
  const other = first === personId ? second : first;
  return other === personId ? null : other;
}

// Blocs : un morceau d'arbre déjà disposé, avec ses éléments (cartes, unions, traits)
// et son contour : pour chaque génération, l'abscisse la plus à gauche et la plus à
// droite qu'il occupe. Abscisses relatives, décalées d'un coup par `shift`.

function emptyBlock() {
  return { items: [], contour: new Map() };
}

function extend(block, generation, min, max) {
  const current = block.contour.get(generation);
  if (current) {
    current[0] = Math.min(current[0], min);
    current[1] = Math.max(current[1], max);
  } else {
    block.contour.set(generation, [min, max]);
  }
}

/** Un bloc d'une seule carte, centrée en 0. */
function cardBlock(personId, generation, role) {
  const block = emptyBlock();
  block.items.push({ type: "card", person: personId, x: 0, g: generation, role });
  extend(block, generation, -CARD_WIDTH / 2, CARD_WIDTH / 2);
  return block;
}

/** Décale tout le bloc de `dx`. */
function shift(block, dx) {
  if (!dx) return block;
  for (const item of block.items) {
    if ("x" in item) item.x += dx;
    if ("x1" in item) item.x1 += dx;
    if ("x2" in item) item.x2 += dx;
  }
  for (const range of block.contour.values()) {
    range[0] += dx;
    range[1] += dx;
  }
  return block;
}

/** Ajoute le bloc `other` (déjà placé) à `block`. */
function merge(block, other) {
  block.items.push(...other.items);
  for (const [generation, [min, max]] of other.contour) extend(block, generation, min, max);
  return block;
}

/**
 * Plus petit décalage à donner à `right` pour qu'il soit tout entier à droite de `left`
 * (avec l'espace GAP), ligne par ligne ; -Infinity s'ils n'ont aucune ligne commune.
 */
function minShift(left, right) {
  let needed = Number.NEGATIVE_INFINITY;
  for (const [generation, [, max]] of left.contour) {
    const other = right.contour.get(generation);
    if (other) needed = Math.max(needed, max - other[0] + GAP);
  }
  return needed;
}

/**
 * Calcule la disposition de l'arbre. Renvoie, en unités du dessin (axe des y vers le
 * bas, la personne centrale en (0, 0)) :
 * - `cards` : une carte par place de personne, { key, person (objet du contrat), x, y,
 *   generation, role ("root", "lineage", "partner", "sibling"), places (nombre de
 *   cartes de la personne), implex (atteinte par plusieurs chemins), repeat (renvoi :
 *   ses proches sont dessinés à une autre place) } ;
 * - `unions` : le point de chaque union entre deux partenaires, { key, union, x, y } ;
 *   entre deux partenaires voisins, il est sur leur ligne ; sinon (un autre conjoint
 *   est entre eux), au-dessus des cartes, sur le trait qui les relie ;
 * - `partnerLinks` : partenaire → point d'union, { x1 (centre de la carte), x2 (point
 *   d'union), person, union, y (ligne), top (haut des cartes), lifted (hauteur du point), level (0 :
 *   voisins), hub (la personne qui a plusieurs conjoints) } ;
 * - `childLinks` : union → enfant, { union, child, x1, y1, x2, y2, barY, kind } (kind : nature de la
 *   filiation) ;
 * - `bounds` : { minX, maxX, minY, maxY }, cartes comprises.
 */
export function layoutTree(tree) {
  const index = indexTree(tree);
  const { persons, unions, childrenOf, parentsOf, unionsOf } = index;

  // Générations de chaque personne, du côté des ascendants (la plus proche : la place
  // où l'on dessine ses parents) et des descendants (où l'on dessine ses enfants).
  const upTarget = (id) => {
    const positive = (persons.get(id)?.generations ?? []).filter((g) => g > 0);
    return positive.length ? Math.min(...positive) : null;
  };
  const downTarget = (id) => {
    const lower = (persons.get(id)?.generations ?? []).filter((g) => g <= 0);
    return lower.length ? Math.max(...lower) : null;
  };
  // Génération où l'on dessine les enfants d'une union : la plus proche de la personne
  // centrale parmi celles de ses partenaires.
  const unionTarget = (union) => {
    const targets = union.partners
      .filter((id) => id !== null)
      .map(downTarget)
      .filter((g) => g !== null);
    return targets.length ? Math.max(...targets) : null;
  };
  const sex = (id) => persons.get(id)?.sex;

  const expandedUp = new Set();
  const expandedDown = new Set();
  const expandedUnions = new Set();

  /**
   * Descendance de `personId`, placée à la génération `g` : sa carte en 0, ses
   * conjoints à droite, puis les enfants de chaque union centrés au-dessous d'elle.
   */
  function layoutDown(personId, g, role) {
    const block = cardBlock(personId, g, role);
    const card = block.items[0];
    const target = downTarget(personId);
    if (expandedDown.has(personId) || (target !== null && target !== g)) return block;
    expandedDown.add(personId);
    card.expanded = true;

    // Les conjoints, de gauche à droite ; un partenaire inconnu : l'union est sur la
    // carte de la personne (ses enfants en partent).
    const groups = [];
    let next = 1;
    for (const union of unionsOf(personId)) {
      const partner = otherPartner(union, personId);
      if (partner === null) {
        block.items.push({ type: "union", union: union.id, x: 0, g, solo: true });
        groups.push({ union, ux: 0, solo: true, level: 0 });
        continue;
      }
      const px = next * SLOT;
      const ux = px - SLOT / 2;
      merge(block, shift(cardBlock(partner, g, "partner"), px));
      block.items.push(
        { type: "partner", person: personId, union: union.id, x1: 0, x2: ux, g, level: next - 1, hub: true },
        { type: "partner", person: partner, union: union.id, x1: px, x2: ux, g, level: next - 1, hub: false },
        { type: "union", union: union.id, x: ux, g, solo: false, level: next - 1 },
      );
      groups.push({ union, ux, solo: false, level: next - 1 });
      next += 1;
    }

    // Les enfants de chaque union, de gauche à droite : chaque fratrie est centrée sous
    // son union, ou poussée à droite de la précédente si la place manque.
    groups.sort((a, b) => a.ux - b.ux);
    for (const { union, ux, solo, level } of groups) {
      const filiations = childrenOf(union.id);
      if (!filiations.length || expandedUnions.has(union.id)) continue;
      const target = unionTarget(union);
      if (target !== null && target !== g) continue;
      expandedUnions.add(union.id);
      const group = emptyBlock();
      const anchors = [];
      for (const filiation of filiations) {
        const child = layoutDown(filiation.child, g - 1, "lineage");
        const dx = anchors.length ? minShift(group, child) : 0;
        merge(group, shift(child, dx));
        anchors.push({ x: dx, filiation });
      }
      const center = (anchors[0].x + anchors.at(-1).x) / 2;
      const dx = Math.max(ux - center, minShift(block, group));
      shift(group, dx);
      merge(block, group);
      for (const { x, filiation } of anchors) {
        block.items.push({
          type: "child",
          group: `u${union.id}`,
          union: union.id,
          child: filiation.child,
          x1: ux,
          x2: x + dx,
          g,
          kind: filiation.kind,
          solo,
          level,
        });
      }
    }
    return block;
  }

  /**
   * Ascendance de `personId`, placée à la génération `g` : sa carte en 0 (sauf pour la
   * personne centrale, dont la carte est dans la descendance), ses autres conjoints du
   * côté `side` (-1 : à gauche, 1 : à droite), puis ses parents centrés au-dessus.
   * `pathUnion` : l'union par laquelle on est arrivé (celle de ses enfants dessinés).
   */
  function layoutUp(personId, g, side, pathUnion, role) {
    const block = role === "root" ? emptyBlock() : cardBlock(personId, g, role);
    const card = block.items[0];

    for (const union of role === "root" ? [] : unionsOf(personId)) {
      if (union.id === pathUnion) continue;
      const partner = otherPartner(union, personId);
      if (partner === null) {
        block.items.push({ type: "union", union: union.id, x: 0, g, solo: true });
        continue;
      }
      // Côté extérieur ; pour un parent seul (side 0), à gauche.
      const direction = side || -1;
      const rank = block.items.filter((item) => item.type === "card").length;
      const px = direction * rank * SLOT;
      const ux = px - (direction * SLOT) / 2;
      merge(block, shift(cardBlock(partner, g, "partner"), px));
      block.items.push(
        { type: "partner", person: personId, union: union.id, x1: 0, x2: ux, g, level: rank - 1, hub: true },
        { type: "partner", person: partner, union: union.id, x1: px, x2: ux, g, level: rank - 1, hub: false },
        { type: "union", union: union.id, x: ux, g, solo: false, level: rank - 1 },
      );
    }

    const target = upTarget(personId);
    if (expandedUp.has(personId) || (target !== null && target !== g)) return block;
    expandedUp.add(personId);
    if (card) card.expanded = true;

    // Les couples de parents (d'ordinaire un seul ; plusieurs pour une adoption), côte
    // à côte, puis centrés ensemble au-dessus de la personne.
    const couples = emptyBlock();
    const anchors = [];
    for (const filiation of parentsOf(personId)) {
      const union = unions.get(filiation.union);
      let [left, right] = union.partners.map((id) => (id === personId ? null : id));
      if (left === null || (sex(left) === "F" && sex(right) === "M")) [left, right] = [right, left];
      if (left === null) continue;
      const couple = layoutUp(left, g + 1, right === null ? 0 : -1, union.id, "lineage");
      let ux = 0;
      if (right !== null) {
        const other = layoutUp(right, g + 1, 1, union.id, "lineage");
        const dx = minShift(couple, other);
        merge(couple, shift(other, dx));
        ux = dx / 2;
        couple.items.push(
          { type: "partner", person: left, union: union.id, x1: 0, x2: ux, g: g + 1, level: 0 },
          { type: "partner", person: right, union: union.id, x1: dx, x2: ux, g: g + 1, level: 0 },
          { type: "union", union: union.id, x: ux, g: g + 1, solo: false },
        );
      } else {
        couple.items.push({ type: "union", union: union.id, x: 0, g: g + 1, solo: true });
      }
      const dx = anchors.length ? minShift(couples, couple) : 0;
      merge(couples, shift(couple, dx));
      anchors.push({ ux: ux + dx, filiation, solo: right === null });
    }
    if (!anchors.length) return block;
    const middle = anchors.reduce((sum, anchor) => sum + anchor.ux, 0) / anchors.length;
    shift(couples, -middle);
    merge(block, couples);
    for (const { ux, filiation, solo } of anchors) {
      block.items.push({
        type: "child",
        group: `u${filiation.union}`,
        union: filiation.union,
        child: personId,
        x1: ux - middle,
        x2: 0,
        g: g + 1,
        kind: filiation.kind,
        solo,
      });
    }
    return block;
  }

  // La personne centrale : sa descendance (avec sa carte) et son ascendance, qui
  // partagent l'abscisse 0 ; elles n'ont aucune ligne en commun.
  const root = index.root;
  const block = layoutDown(root, 0, "root");
  const up = layoutUp(root, 0, 0, null, "root");
  merge(block, up);

  // Abscisse de chaque union placée (pour y rattacher la fratrie).
  const unionX = new Map();
  for (const item of block.items) {
    if (item.type === "union" && !unionX.has(item.union)) unionX.set(item.union, item);
  }

  // La fratrie, sur la ligne 0, de part et d'autre de la personne centrale et de ses
  // conjoints : rangée selon la place de l'union dont chacun est issu.
  const siblings = tree.persons
    .filter((person) => person.sibling && person.id !== root)
    .map((person) => {
      const places = parentsOf(person.id)
        .map((filiation) => unionX.get(filiation.union)?.x)
        .filter((x) => x !== undefined);
      return { person, key: places.length ? Math.min(...places) : Number.NEGATIVE_INFINITY };
    })
    .sort((a, b) => a.key - b.key || index.birth(a.person.id) - index.birth(b.person.id));
  const [rowMin, rowMax] = block.contour.get(0);
  const left = siblings.filter((sibling) => sibling.key <= 1e-6);
  const right = siblings.filter((sibling) => sibling.key > 1e-6);
  const placeSibling = (person, x) => {
    merge(block, shift(cardBlock(person.id, 0, "sibling"), x));
    for (const filiation of parentsOf(person.id)) {
      const union = unionX.get(filiation.union);
      if (!union) continue;
      block.items.push({
        type: "child",
        group: `u${filiation.union}`,
        union: filiation.union,
        child: person.id,
        x1: union.x,
        x2: x,
        g: union.g,
        kind: filiation.kind,
        solo: union.solo,
        level: union.level ?? 0,
      });
    }
  };
  left.forEach(({ person }, i) => {
    placeSibling(person, rowMin - GAP - CARD_WIDTH / 2 - (left.length - 1 - i) * SLOT);
  });
  right.forEach(({ person }, i) => {
    placeSibling(person, rowMax + GAP + CARD_WIDTH / 2 + i * SLOT);
  });

  return finish(block, persons, unions);
}

/** Des éléments des blocs au résultat de layoutTree : coordonnées et marques d'implexe. */
function finish(block, persons, unions) {
  const yOf = (g) => -g * ROW_HEIGHT;
  // Point d'une union entre deux partenaires non voisins : au-dessus des cartes.
  const liftedY = (g, level) => (level ? yOf(g) - CARD_HEIGHT / 2 - LIFT * level : yOf(g));
  const cardItems = block.items.filter((item) => item.type === "card");

  // Places de chaque personne ; la place « principale » est celle où ses proches sont
  // dessinés (sinon la première) : les autres sont des renvois.
  const byPerson = new Map();
  for (const item of cardItems) push(byPerson, item.person, item);
  const main = new Map();
  for (const [id, items] of byPerson) {
    main.set(id, items.find((item) => item.expanded) ?? items[0]);
  }

  const cards = cardItems.map((item, i) => {
    const person = persons.get(item.person);
    const places = byPerson.get(item.person).length;
    return {
      key: `c${i}`,
      person,
      x: item.x,
      y: yOf(item.g),
      generation: item.g,
      role: item.role,
      places,
      implex: places > 1 || Boolean(person.implex),
      repeat: main.get(item.person) !== item,
    };
  });

  const unionMarks = block.items
    .filter((item) => item.type === "union" && !item.solo)
    .map((item, i) => ({
      key: `u${i}`,
      union: unions.get(item.union),
      x: item.x,
      y: liftedY(item.g, item.level),
    }));

  const partnerLinks = block.items
    .filter((item) => item.type === "partner")
    .map((item) => ({
      person: item.person,
      union: item.union,
      x1: item.x1,
      x2: item.x2,
      y: yOf(item.g),
      top: yOf(item.g) - CARD_HEIGHT / 2,
      lifted: liftedY(item.g, item.level),
      level: item.level,
      hub: Boolean(item.hub),
    }));

  // Barres des enfants : sur chaque ligne, les fratries dont les barres se
  // chevaucheraient sont mises à des hauteurs différentes (le moins possible).
  const childItems = block.items.filter((item) => item.type === "child");
  const levels = barLevels(childItems);
  const childLinks = childItems.map((item) => {
    const y = yOf(item.g);
    const y2 = yOf(item.g - 1) - CARD_HEIGHT / 2;
    const free = ROW_HEIGHT - CARD_HEIGHT;
    return {
      union: item.union,
      child: item.child,
      x1: item.x1,
      y1: item.solo ? y + CARD_HEIGHT / 2 : liftedY(item.g, item.level),
      x2: item.x2,
      y2,
      // Au plus quatre hauteurs : au-delà, les barres se partagent la plus basse.
      barY: y2 - free / 2 + Math.min(levels.get(item), 3) * BAR_STEP,
      kind: item.kind,
    };
  });

  const xs = cards.map((card) => card.x);
  const ys = cards.map((card) => card.y);
  const bounds = {
    minX: Math.min(...xs) - CARD_WIDTH / 2,
    maxX: Math.max(...xs) + CARD_WIDTH / 2,
    minY: Math.min(...ys) - CARD_HEIGHT / 2,
    maxY: Math.max(...ys) + CARD_HEIGHT / 2,
  };
  return { cards, unions: unionMarks, partnerLinks, childLinks, bounds };
}

/**
 * Hauteur de barre (0, 1, 2…) de chaque trait d'enfant : les traits d'une même union
 * partagent une barre ; sur une même ligne, deux barres qui se chevauchent prennent des
 * hauteurs différentes (répartition gloutonne, de gauche à droite).
 */
function barLevels(childItems) {
  const groups = new Map();
  for (const item of childItems) push(groups, `${item.g}:${item.group}`, item);
  const spans = [...groups.values()].map((items) => {
    const xs = items.flatMap((item) => [item.x1, item.x2]);
    return { g: items[0].g, min: Math.min(...xs), max: Math.max(...xs), items };
  });
  spans.sort((a, b) => a.g - b.g || a.min - b.min);
  const levels = new Map();
  const ends = new Map(); // par ligne : abscisse de fin de chaque hauteur déjà prise
  for (const span of spans) {
    const taken = ends.get(span.g) ?? [];
    let level = taken.findIndex((end) => end < span.min - 1);
    if (level === -1) level = taken.length;
    taken[level] = span.max;
    ends.set(span.g, taken);
    for (const item of span.items) levels.set(item, level);
  }
  return levels;
}
