// Du contrat JSON « Network » (GET /api/v1/reseau) aux nœuds et arêtes du graphe.
//
// Deux sortes de nœuds : les personnes, et les unions (un petit nœud par couple, qui
// relie les partenaires à leurs enfants). Deux sortes d'arêtes : partenaire → union, et
// union → enfant. Aucune dépendance : fonction pure, facile à relire.

/**
 * Construit le graphe d'un réseau. `previous` (facultatif) : les positions du graphe
 * précédent, par identifiant de nœud, pour que les personnes déjà affichées ne sautent
 * pas lors d'un recentrage ; elles sont décalées pour que la nouvelle personne centrale
 * arrive au centre (0, 0).
 *
 * Renvoie { nodes, links } au format de d3-force : chaque nœud a un `id` unique
 * (« p12 » pour la personne 12, « u3 » pour l'union 3), chaque arête un `source` et un
 * `target` qui sont des identifiants de nœuds.
 */
export function buildGraph(network, previous = new Map()) {
  const nodes = [];
  const links = [];
  const ids = new Set();

  // Décalage : la nouvelle personne centrale, si elle était déjà affichée, passe en (0, 0).
  const rootId = network.root === null ? null : `p${network.root}`;
  const origin = (rootId && previous.get(rootId)) || { x: 0, y: 0 };

  function addNode(node) {
    const known = previous.get(node.id);
    if (known) {
      node.x = known.x - origin.x;
      node.y = known.y - origin.y;
    }
    nodes.push(node);
    ids.add(node.id);
  }

  for (const person of network.persons) {
    addNode({
      id: `p${person.id}`,
      type: "person",
      person,
      root: person.id === network.root,
      expandable: person.expandable,
      degree: person.degree,
    });
  }

  for (const union of network.unions) {
    addNode({ id: `u${union.id}`, type: "union", union });
    for (const partner of union.partners) {
      // Un partenaire inconnu (null) n'a pas de nœud.
      if (partner !== null && ids.has(`p${partner}`)) {
        links.push({ source: `p${partner}`, target: `u${union.id}`, type: "partner" });
      }
    }
  }

  for (const filiation of network.filiations) {
    const source = `u${filiation.union}`;
    const target = `p${filiation.child}`;
    // Le contrat garantit que les deux bouts sont dans le réseau ; on reste prudent.
    if (ids.has(source) && ids.has(target)) {
      links.push({
        source,
        target,
        type: "child",
        // Filiation adoptive, d'accueil… : arête en pointillés.
        biological: filiation.kind === "biological",
        kind: filiation.kind,
      });
    }
  }

  // La personne centrale est fixée au centre : le reste s'organise autour d'elle.
  const root = nodes.find((node) => node.root);
  if (root) {
    root.fx = 0;
    root.fy = 0;
  }

  return { nodes, links };
}
