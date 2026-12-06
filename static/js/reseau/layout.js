// Disposition en couches du graphe en réseau : les parents au-dessus, les enfants
// au-dessous, chaque union entre les deux, et le moins possible de liens qui se croisent.
//
// Pourquoi : un graphe de forces seul croise souvent des liens, alors qu'une famille sans
// implexe est un arbre, qu'on peut toujours dessiner sans croisement. On calcule donc ici
// une position cible (tx, ty) pour chaque nœud ; la simulation de forces (view.js) ne
// fait ensuite que tirer doucement chaque nœud vers sa cible, ce qui garde le graphe
// vivant et déplaçable sans défaire la disposition.
//
// Étapes, sur chaque groupe de personnes reliées (composante) :
// 1. les niveaux : tout lien va d'un niveau au suivant (partenaire → union → enfant),
//    donc un parcours en largeur depuis la personne centrale donne à chaque nœud son
//    niveau relatif (personnes et unions alternent : une génération = deux niveaux) ;
// 2. l'ordre dans chaque niveau : d'abord l'ordre de découverte d'un parcours en
//    profondeur, puis des passes de barycentre (chaque nœud se place à la moyenne de ses
//    voisins du niveau d'à côté) et d'échanges de voisins, en gardant l'ordre qui a le
//    moins de croisements ;
// 3. les abscisses : chaque nœud au plus près de la moyenne de ses voisins, dans l'ordre
//    trouvé et sans chevauchement ;
// 4. les groupes sont rangés côte à côte, en lignes, celui de la personne centrale en
//    premier, puis tout est décalé pour que la personne centrale soit en (0, 0).
//
// Aucune dépendance : fonctions pures, testables dans la console du navigateur.

// Écart vertical entre deux niveaux (une génération = deux niveaux : personnes, unions).
const LEVEL_HEIGHT = 50;
// Largeur réservée à un nœud dans son niveau (une personne a son nom dessous).
const PERSON_WIDTH = 110;
const UNION_WIDTH = 30;
// Écart entre deux groupes sans lien entre eux.
const COMPONENT_GAP = 80;
// Au-delà de ce nombre de nœuds, on fait moins de passes pour ne pas bloquer la page.
const LARGE_GRAPH = 1500;

const width = (node) => (node.type === "union" ? UNION_WIDTH : PERSON_WIDTH);

/**
 * Calcule la position cible (tx, ty) de chaque nœud d'un graphe { nodes, links } (voir
 * graph.js). Les liens doivent désigner leurs bouts par identifiant (source, target).
 * Modifie les nœuds en place et renvoie le graphe.
 */
export function layout(graph) {
  const { nodes, links } = graph;
  const byId = new Map(nodes.map((node) => [node.id, node]));
  // Voisins de chaque nœud : au-dessous (le lien part de lui) et au-dessus.
  const below = new Map(nodes.map((node) => [node.id, []]));
  const above = new Map(nodes.map((node) => [node.id, []]));
  for (const link of links) {
    const source = idOf(link.source);
    const target = idOf(link.target);
    if (!byId.has(source) || !byId.has(target)) continue;
    below.get(source).push(target);
    above.get(target).push(source);
  }

  // Composantes, celle de la personne centrale d'abord, puis par personne d'id croissant
  // (l'ordre des nœuds reçus).
  const root = nodes.find((node) => node.root);
  const starts = root ? [root, ...nodes.filter((node) => node !== root)] : nodes;
  const seen = new Set();
  const components = [];
  for (const start of starts) {
    if (!seen.has(start.id)) components.push(placeComponent(start, byId, below, above, seen));
  }

  packComponents(components);

  // La personne centrale en (0, 0).
  const origin = root ? { x: root.tx, y: root.ty } : { x: 0, y: 0 };
  for (const node of nodes) {
    node.tx -= origin.x;
    node.ty -= origin.y;
  }
  return graph;
}

function idOf(end) {
  return typeof end === "object" ? end.id : end;
}

/** Dispose une composante à partir de `start` ; renvoie ses nœuds et sa boîte. */
function placeComponent(start, byId, below, above, seen) {
  // 1. Niveaux, par un parcours en largeur. En cas de conflit (implexe à des
  //    générations différentes), le premier niveau trouvé l'emporte.
  const level = new Map([[start.id, 0]]);
  const queue = [start.id];
  seen.add(start.id);
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    for (const [neighbors, step] of [
      [below.get(id), 1],
      [above.get(id), -1],
    ]) {
      for (const other of neighbors) {
        if (!level.has(other)) {
          level.set(other, level.get(id) + step);
          seen.add(other);
          queue.push(other);
        }
      }
    }
  }
  const members = queue.map((id) => byId.get(id));

  // Voisins aux niveaux adjacents seulement (les autres liens ne comptent pas pour
  // l'ordre : ils ne viennent que d'un implexe).
  const up = new Map();
  const down = new Map();
  for (const node of members) {
    const l = level.get(node.id);
    up.set(node.id, [...above.get(node.id), ...below.get(node.id)].filter((o) => level.get(o) === l - 1));
    down.set(node.id, [...above.get(node.id), ...below.get(node.id)].filter((o) => level.get(o) === l + 1));
  }

  // 2. Ordre dans chaque niveau. L'ordre de départ compte beaucoup : on essaie celui du
  //    parcours depuis la personne centrale, puis depuis quelques nœuds du niveau le plus
  //    haut et du plus bas, et on garde celui qui finit avec le moins de croisements.
  const levels = [...new Set(level.values())].sort((a, b) => a - b);
  const top = members.filter((node) => level.get(node.id) === levels[0]);
  const bottom = members.filter((node) => level.get(node.id) === levels.at(-1));
  const candidates =
    members.length > LARGE_GRAPH
      ? [start]
      : [start, ...top.slice(0, 4), ...bottom.slice(0, 2)];
  let order = null;
  let fewest = Infinity;
  for (const candidate of new Set(candidates)) {
    const tried = reduceCrossings(dfsOrder(candidate.id, levels, level, up, down), up, down, members.length);
    const count = totalCrossings(tried, down);
    if (count < fewest) {
      order = tried;
      fewest = count;
    }
    if (fewest === 0) break;
  }

  // 3. Abscisses.
  const x = assignX(order, up, down, byId);
  let minX = Infinity;
  let maxX = -Infinity;
  for (const [index, layer] of order.entries()) {
    for (const id of layer) {
      const node = byId.get(id);
      node.tx = x.get(id);
      node.ty = levels[index] * LEVEL_HEIGHT;
      minX = Math.min(minX, node.tx - width(node) / 2);
      maxX = Math.max(maxX, node.tx + width(node) / 2);
    }
  }
  return {
    members,
    minX,
    maxX,
    minY: levels[0] * LEVEL_HEIGHT,
    maxY: levels.at(-1) * LEVEL_HEIGHT,
  };
}

/**
 * Ordre de départ : chaque niveau dans l'ordre de découverte d'un parcours en profondeur
 * depuis `startId` (pour une union : ses partenaires, puis ses enfants ; pour une
 * personne : ses parents, puis ses unions). Les sous-familles restent ainsi groupées.
 */
function dfsOrder(startId, levels, level, up, down) {
  const layers = new Map(levels.map((l) => [l, []]));
  const visited = new Set();
  const stack = [startId];
  while (stack.length) {
    const id = stack.pop();
    if (visited.has(id)) continue;
    visited.add(id);
    layers.get(level.get(id)).push(id);
    const next = [...up.get(id), ...down.get(id)].filter((o) => !visited.has(o));
    for (let i = next.length - 1; i >= 0; i--) stack.push(next[i]);
  }
  return levels.map((l) => layers.get(l));
}

/** Nombre de croisements entre deux niveaux voisins, d'après l'ordre de chacun. */
function layerCrossings(upper, lower, down) {
  const position = new Map(lower.map((id, index) => [id, index]));
  const edges = [];
  for (const [index, id] of upper.entries()) {
    for (const other of down.get(id)) {
      if (position.has(other)) edges.push([index, position.get(other)]);
    }
  }
  let count = 0;
  for (let i = 0; i < edges.length; i++) {
    for (let j = i + 1; j < edges.length; j++) {
      const [a, b] = edges[i];
      const [c, d] = edges[j];
      if ((a - c) * (b - d) < 0) count++;
    }
  }
  return count;
}

function totalCrossings(order, down) {
  let count = 0;
  for (let i = 0; i + 1 < order.length; i++) count += layerCrossings(order[i], order[i + 1], down);
  return count;
}

/** Trie un niveau par barycentre de ses voisins dans le niveau `reference`. */
function sortByBarycenter(layer, reference, neighbors) {
  const position = new Map(reference.map((id, index) => [id, index]));
  const keyed = layer.map((id, index) => {
    const placed = neighbors.get(id).filter((o) => position.has(o));
    const key = placed.length
      ? placed.reduce((sum, o) => sum + position.get(o), 0) / placed.length
      : null;
    return { id, index, key };
  });
  // Un nœud sans voisin dans la référence garde sa place relative.
  let last = -1;
  for (const item of keyed) {
    if (item.key === null) item.key = last;
    else last = item.key;
  }
  keyed.sort((a, b) => a.key - b.key || a.index - b.index);
  return keyed.map((item) => item.id);
}

/** Échange deux voisins d'un niveau tant que cela réduit les croisements. */
function transpose(order, up, down) {
  let improved = true;
  let rounds = 0;
  while (improved && rounds++ < 10) {
    improved = false;
    for (let l = 0; l < order.length; l++) {
      const layer = order[l];
      for (let i = 0; i + 1 < layer.length; i++) {
        const before = localCrossings(order, l, up, down);
        [layer[i], layer[i + 1]] = [layer[i + 1], layer[i]];
        if (localCrossings(order, l, up, down) < before) improved = true;
        else [layer[i], layer[i + 1]] = [layer[i + 1], layer[i]];
      }
    }
  }
}

function localCrossings(order, l, up, down) {
  let count = 0;
  if (l > 0) count += layerCrossings(order[l - 1], order[l], down);
  if (l + 1 < order.length) count += layerCrossings(order[l], order[l + 1], down);
  return count;
}

/** Passes de barycentre alternées (vers le bas, vers le haut) ; garde le meilleur ordre. */
function reduceCrossings(initial, up, down, size) {
  const copy = (order) => order.map((layer) => [...layer]);
  let best = copy(initial);
  let bestCount = totalCrossings(best, down);
  if (bestCount === 0) return best;
  const passes = size > LARGE_GRAPH ? 2 : 12;
  let order = copy(initial);
  for (let pass = 0; pass < passes && bestCount > 0; pass++) {
    if (pass % 2 === 0) {
      for (let l = 1; l < order.length; l++) order[l] = sortByBarycenter(order[l], order[l - 1], up);
    } else {
      for (let l = order.length - 2; l >= 0; l--) {
        order[l] = sortByBarycenter(order[l], order[l + 1], down);
      }
    }
    if (size <= LARGE_GRAPH) transpose(order, up, down);
    const count = totalCrossings(order, down);
    if (count < bestCount) {
      best = copy(order);
      bestCount = count;
    }
  }
  return best;
}

/**
 * Abscisses dans l'ordre donné : chaque nœud au plus près de la moyenne de ses voisins
 * des niveaux adjacents, sans chevauchement. Plusieurs passes, de haut en bas puis de
 * bas en haut ; chaque niveau est placé par deux balayages (de gauche à droite et de
 * droite à gauche) dont on prend la moyenne, qui respecte encore les écarts.
 */
function assignX(order, up, down, byId) {
  const x = new Map();
  for (const layer of order) {
    let cursor = 0;
    for (const id of layer) {
      const w = width(byId.get(id));
      x.set(id, cursor + w / 2);
      cursor += w;
    }
  }
  const gap = (a, b) => (width(byId.get(a)) + width(byId.get(b))) / 2;

  function place(layer) {
    const wanted = layer.map((id) => {
      const neighbors = [...up.get(id), ...down.get(id)];
      if (!neighbors.length) return x.get(id);
      return neighbors.reduce((sum, o) => sum + x.get(o), 0) / neighbors.length;
    });
    const left = [];
    for (let i = 0; i < layer.length; i++) {
      left[i] = i === 0 ? wanted[i] : Math.max(wanted[i], left[i - 1] + gap(layer[i - 1], layer[i]));
    }
    const right = [];
    for (let i = layer.length - 1; i >= 0; i--) {
      right[i] =
        i === layer.length - 1
          ? wanted[i]
          : Math.min(wanted[i], right[i + 1] - gap(layer[i], layer[i + 1]));
    }
    layer.forEach((id, i) => x.set(id, (left[i] + right[i]) / 2));
  }

  for (let pass = 0; pass < 8; pass++) {
    const layers = pass % 2 === 0 ? order : [...order].reverse();
    for (const layer of layers) place(layer);
  }
  return x;
}

/** Range les composantes en lignes, de gauche à droite, la première étant la plus utile. */
function packComponents(components) {
  if (!components.length) return;
  const area = components.reduce(
    (sum, c) => sum + (c.maxX - c.minX + COMPONENT_GAP) * (c.maxY - c.minY + 2 * LEVEL_HEIGHT),
    0,
  );
  // Largeur d'une ligne : celle de la plus grande composante, au moins un carré.
  const rowWidth = Math.max(...components.map((c) => c.maxX - c.minX), Math.sqrt(area) * 1.5);
  let x = 0;
  let y = 0;
  let rowHeight = 0;
  for (const component of components) {
    const w = component.maxX - component.minX;
    const h = component.maxY - component.minY;
    if (x > 0 && x + w > rowWidth) {
      x = 0;
      y += rowHeight + 2 * LEVEL_HEIGHT;
      rowHeight = 0;
    }
    const dx = x - component.minX;
    const dy = y - component.minY;
    for (const node of component.members) {
      node.tx += dx;
      node.ty += dy;
    }
    x += w + COMPONENT_GAP;
    rowHeight = Math.max(rowHeight, h);
  }
}

/**
 * Nombre de croisements entre segments [x1, y1, x2, y2] (deux segments qui partagent
 * un bout ne se croisent pas). Sert à mesurer la disposition, par exemple dans la
 * console du navigateur :
 *   const { countCrossings } = await import("/static/js/reseau/layout.js");
 *   countCrossings([...document.querySelectorAll("[data-role=graph] line")]
 *     .map((l) => ["x1", "y1", "x2", "y2"].map((a) => +l.getAttribute(a))));
 */
export function countCrossings(segments) {
  const orientation = (px, py, qx, qy, rx, ry) => (qx - px) * (ry - py) - (qy - py) * (rx - px);
  const same = (ax, ay, bx, by) => Math.abs(ax - bx) < 1e-6 && Math.abs(ay - by) < 1e-6;
  let count = 0;
  for (let i = 0; i < segments.length; i++) {
    const [x1, y1, x2, y2] = segments[i];
    for (let j = i + 1; j < segments.length; j++) {
      const [x3, y3, x4, y4] = segments[j];
      if (
        same(x1, y1, x3, y3) ||
        same(x1, y1, x4, y4) ||
        same(x2, y2, x3, y3) ||
        same(x2, y2, x4, y4)
      ) {
        continue;
      }
      const d1 = orientation(x3, y3, x4, y4, x1, y1);
      const d2 = orientation(x3, y3, x4, y4, x2, y2);
      const d3 = orientation(x1, y1, x2, y2, x3, y3);
      const d4 = orientation(x1, y1, x2, y2, x4, y4);
      if (d1 * d2 < 0 && d3 * d4 < 0) count++;
    }
  }
  return count;
}
