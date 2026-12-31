// Du contrat JSON « Network » (GET /api/v1/reseau) aux nœuds et arêtes du graphe, et
// lectures de la famille dans les données chargées (proches d'une personne, réseau
// proche à mettre en évidence).
//
// Deux sortes de nœuds : les personnes, et les unions (un petit nœud par couple, qui
// relie les partenaires à leurs enfants). Deux sortes d'arêtes : partenaire → union, et
// union → enfant. Fonctions pures, faciles à relire.

import { seed, setRadii } from "./years.js";

/**
 * Construit le graphe d'un réseau. Tous les réseaux partagent un même plan, où la distance
 * au centre est l'ancienneté de la naissance (`radius`, voir years.js). Chaque nœud part,
 * dans l'ordre :
 * - de sa place dans le graphe précédent (`previous`, facultatif : positions par
 *   identifiant de nœud, { x, y }), lors d'un recentrage ;
 * - sinon de la position enregistrée de la personne (`position` du contrat) ;
 * - sinon d'une place sur son cercle, près de ses voisins déjà placés (voir `seed`).
 *
 * Renvoie { nodes, links } au format de d3-force : chaque nœud a un `id` unique
 * (« p12 » pour la personne 12, « u3 » pour l'union 3), chaque arête un `source` et un
 * `target` qui sont des identifiants de nœuds. `saved` : la position enregistrée d'une
 * personne ({ x, y } ou null), pour n'enregistrer que ce qui a bougé.
 */
export function buildGraph(network, previous = new Map(), currentYear = new Date().getFullYear()) {
  const nodes = [];
  const links = [];
  const ids = new Set();

  function addNode(node, saved = null) {
    const start = previous.get(node.id) ?? saved;
    // `known` : le nœud a une place (enregistrée ou affichée), pas seulement calculée ici.
    node.known = Boolean(start);
    if (start) {
      node.x = start.x;
      node.y = start.y;
    }
    nodes.push(node);
    ids.add(node.id);
  }

  for (const person of network.persons) {
    const saved = person.position ?? null;
    addNode(
      {
        id: `p${person.id}`,
        type: "person",
        person,
        root: person.id === network.root,
        // Ajoutée pour montrer un chemin de parenté : sa place n'est pas enregistrée.
        transient: Boolean(person.transient),
        expandable: person.expandable,
        degree: person.degree,
        saved: saved && { x: saved.x, y: saved.y },
      },
      saved,
    );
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

  setRadii(nodes, links, currentYear);
  seed(nodes, links);
  return { nodes, links };
}

/**
 * Index de la famille d'un réseau chargé : qui est partenaire ou enfant de quelle union.
 * Seules les personnes et unions du réseau y figurent.
 */
export function familyIndex(network) {
  const persons = new Map(network.persons.map((person) => [person.id, person]));
  const unions = new Map(network.unions.map((union) => [union.id, union]));
  const asPartner = new Map(); // personne → unions dont elle est partenaire
  const asChild = new Map(); // personne → [{ union, kind }] dont elle est issue
  const children = new Map(); // union → [{ child, kind }]
  const push = (map, key, value) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  };
  for (const union of network.unions) {
    for (const partner of union.partners) {
      if (partner !== null && persons.has(partner)) push(asPartner, partner, union);
    }
  }
  for (const filiation of network.filiations) {
    const union = unions.get(filiation.union);
    if (!union || !persons.has(filiation.child)) continue;
    push(asChild, filiation.child, { union, kind: filiation.kind });
    push(children, union.id, { child: filiation.child, kind: filiation.kind });
  }
  return { persons, unions, asPartner, asChild, children };
}

/** Membres d'une union présents dans le réseau : partenaires connus et enfants. */
function members(index, union) {
  const partners = union.partners.filter((id) => id !== null && index.persons.has(id));
  return [...partners, ...(index.children.get(union.id) ?? []).map((c) => c.child)];
}

/**
 * Proches d'une personne dans le réseau chargé : parents, conjoints, enfants, frères et
 * sœurs. Chaque proche : { person, kind } (nature de la filiation pour un parent ou un
 * enfant), ou { person, union } pour un conjoint. Une personne hors du réseau n'y est pas.
 */
export function relatives(index, personId) {
  const unique = (list) => {
    const seen = new Set();
    return list.filter((item) => !seen.has(item.person.id) && seen.add(item.person.id));
  };
  const origins = index.asChild.get(personId) ?? [];
  const own = index.asPartner.get(personId) ?? [];
  const parents = origins.flatMap(({ union, kind }) =>
    union.partners
      .filter((id) => id !== null && index.persons.has(id))
      .map((id) => ({ person: index.persons.get(id), kind })),
  );
  const siblings = origins.flatMap(({ union }) =>
    (index.children.get(union.id) ?? [])
      .filter((c) => c.child !== personId)
      .map((c) => ({ person: index.persons.get(c.child), kind: c.kind })),
  );
  const partners = own.flatMap((union) =>
    union.partners
      .filter((id) => id !== null && id !== personId && index.persons.has(id))
      .map((id) => ({ person: index.persons.get(id), union })),
  );
  const children = own.flatMap((union) =>
    (index.children.get(union.id) ?? []).map((c) => ({
      person: index.persons.get(c.child),
      kind: c.kind,
    })),
  );
  return {
    parents: unique(parents),
    partners: unique(partners),
    children: unique(children),
    siblings: unique(siblings),
  };
}

/**
 * Réseau proche d'une personne, à `scope` pas d'elle : les identifiants des nœuds
 * (« p12 », « u3 ») à mettre en évidence.
 *
 * Un pas mène d'une personne à tous les membres (partenaires et enfants) des unions
 * auxquelles elle appartient, comme enfant ou comme partenaire. Portée 1 : ses parents,
 * ses frères et sœurs, ses conjoints et ses enfants ; portée 2 : en plus leurs propres
 * parents, frères et sœurs, conjoints et enfants (grands-parents, oncles, neveux,
 * beaux-parents, petits-enfants…), et ainsi de suite.
 *
 * Une union est mise en évidence si au moins deux de ses membres présents le sont (ou
 * son seul membre) : elle relie alors des personnes en évidence. Une arête l'est si ses
 * deux bouts le sont.
 */
export function neighborhood(index, personId, scope) {
  const reached = new Set([personId]);
  let frontier = [personId];
  for (let step = 0; step < scope && frontier.length; step++) {
    const next = [];
    for (const id of frontier) {
      const unions = [
        ...(index.asPartner.get(id) ?? []),
        ...(index.asChild.get(id) ?? []).map((origin) => origin.union),
      ];
      for (const union of unions) {
        for (const other of members(index, union)) {
          if (!reached.has(other)) {
            reached.add(other);
            next.push(other);
          }
        }
      }
    }
    frontier = next;
  }
  const ids = new Set([...reached].map((id) => `p${id}`));
  for (const union of index.unions.values()) {
    const present = members(index, union);
    const inside = present.filter((id) => reached.has(id)).length;
    if (inside >= Math.min(2, present.length) && inside > 0) ids.add(`u${union.id}`);
  }
  return ids;
}

/**
 * Le réseau affiché, complété des personnes, unions et filiations d'un chemin de parenté
 * (réponse de GET /api/v1/parente) qui n'y sont pas, au-delà des degrés demandés. Les
 * personnes ajoutées sont marquées `transient`. Renvoie { network, added } (`added` :
 * nombre de personnes ajoutées) ; le réseau d'origine n'est pas modifié. Sans rien à
 * ajouter, `network` est le réseau d'origine.
 */
export function withPath(network, path) {
  const persons = new Set(network.persons.map((person) => person.id));
  const unions = new Set(network.unions.map((union) => union.id));
  const filiations = new Set(network.filiations.map((f) => `${f.union}-${f.child}`));
  const newPersons = path.persons
    .filter((person) => !persons.has(person.id))
    .map((person) => ({ ...person, degree: null, expandable: false, transient: true }));
  const newUnions = path.unions.filter((union) => !unions.has(union.id));
  const newFiliations = path.filiations.filter((f) => !filiations.has(`${f.union}-${f.child}`));
  if (!newPersons.length && !newUnions.length && !newFiliations.length) {
    return { network, added: 0 };
  }
  return {
    network: {
      ...network,
      persons: [...network.persons, ...newPersons],
      unions: [...network.unions, ...newUnions],
      filiations: [...network.filiations, ...newFiliations],
    },
    added: newPersons.length,
  };
}

/**
 * Les nœuds d'un chemin de parenté. `ids` (« p12 », « u3 ») : les personnes par où il
 * passe et les unions traversées. `around` : les parents communs d'où il redescend : le
 * chemin passe par leur union, pas par eux.
 */
export function pathNodes(path) {
  const ids = new Set(path.unions.map((union) => `u${union.id}`));
  const around = new Set();
  for (const { persons } of path.chain) {
    for (const id of persons) (persons.length > 1 ? around : ids).add(`p${id}`);
  }
  return { ids, around };
}
