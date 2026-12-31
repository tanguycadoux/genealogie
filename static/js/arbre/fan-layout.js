// Disposition de l'éventail des ancêtres (#69) : du contrat JSON « Tree » aux secteurs
// d'un cercle complet. Aucune dépendance (ni D3, ni DOM) : des fonctions pures.
//
// Principes :
// - la personne centrale au centre, un anneau par génération : 2 puis 4, 8… places. La
//   place `slot` de la génération g a ses parents aux places 2·slot et 2·slot + 1 de la
//   génération g + 1 (père puis mère) ; l'angle part du bas et tourne dans le sens des
//   aiguilles d'une montre : côté du père à gauche, côté de la mère à droite ;
// - deux places par personne : les parents d'une seule filiation, biologique de
//   préférence, puis de nature inconnue, puis adoptive, d'accueil ou autre. Les autres
//   parents sont donnés à côté (`others`) ;
// - un parent inconnu d'une personne connue a sa case (`unknown`) ; rien au-delà ;
// - implexe : comme dans l'arbre, les ascendants d'une personne atteinte par plusieurs
//   chemins ne sont dessinés qu'à sa place la plus proche du centre ; les autres sont des
//   renvois (`repeat`).

import { indexTree } from "./layout.js";

/** Ordre de préférence des filiations : la première donne les parents de l'éventail. */
const KIND_RANK = { biological: 0, unknown: 1 };

/** Les deux partenaires d'une union, le père (à défaut le premier) puis la mère. */
function couple(union, persons) {
  let [father, mother] = union.partners.map((id) => (id !== null && persons.has(id) ? id : null));
  const sex = (id) => persons.get(id)?.sex;
  if (sex(father) === "F" && sex(mother) !== "F") [father, mother] = [mother, father];
  else if (sex(mother) === "M" && sex(father) !== "M") [father, mother] = [mother, father];
  return [father, mother];
}

/**
 * `tree` : l'arbre de l'API (tous les ascendants) ; `generations` : nombre d'anneaux voulu,
 * null pour tous. Renvoie :
 * - `cards` : une par place connue, { key, person, generation, slot, role ("root" ou
 *   "lineage"), kind (filiation qui l'a placée), others (parents d'autres filiations),
 *   places, implex, repeat } ;
 * - `unknown` : les cases des parents inconnus, { key, generation, slot, child (personne),
 *   parent ("father" ou "mother") } ;
 * - `depth` : générations d'ancêtres connues ; `shown` : anneaux de personnes dessinés ;
 * - `childLinks`, `partnerLinks` : les liens montrés (pour le chemin de parenté).
 */
export function layoutFan(tree, generations = null) {
  const { root, persons, unions, parentsOf } = indexTree(tree);

  // Parcours complet, génération par génération (donc la place la plus proche d'abord).
  const places = [{ person: root, generation: 0, slot: 0, kind: null }];
  const expanded = new Set();
  for (let i = 0; i < places.length; i++) {
    const place = places[i];
    place.repeat = expanded.has(place.person);
    if (place.repeat) continue;
    expanded.add(place.person);
    const filiations = [...parentsOf(place.person)]
      .filter((f) => couple(unions.get(f.union), persons).some((id) => id !== null))
      .sort((a, b) => (KIND_RANK[a.kind] ?? 2) - (KIND_RANK[b.kind] ?? 2) || a.union - b.union);
    const [main, ...rest] = filiations;
    place.main = main ?? null;
    place.parents = main ? couple(unions.get(main.union), persons) : [null, null];
    place.others = rest
      .flatMap((f) => couple(unions.get(f.union), persons).map((id) => ({ id, kind: f.kind })))
      .filter(({ id }) => id !== null && !place.parents.includes(id))
      .map(({ id, kind }) => ({ person: persons.get(id), kind }));
    place.parents.forEach((id, side) => {
      if (id === null) return;
      places.push({
        person: id,
        generation: place.generation + 1,
        slot: 2 * place.slot + side,
        kind: main.kind,
      });
    });
  }

  const depth = places.at(-1).generation;
  const shown = generations === null ? depth : Math.min(generations, depth);
  const visible = places.filter((place) => place.generation <= shown);

  const count = new Map();
  for (const place of visible) count.set(place.person, (count.get(place.person) ?? 0) + 1);

  const cards = [];
  const unknown = [];
  const childLinks = [];
  const partnerLinks = [];
  for (const place of visible) {
    const person = persons.get(place.person);
    cards.push({
      key: `${place.generation}:${place.slot}`,
      person,
      generation: place.generation,
      slot: place.slot,
      role: place.generation === 0 ? "root" : "lineage",
      kind: place.kind,
      others: place.others ?? [],
      places: count.get(place.person),
      implex: count.get(place.person) > 1 || Boolean(person.implex),
      repeat: place.repeat,
    });
    if (place.repeat) continue;
    // Au dernier anneau choisi, les parents ne sont montrés que s'il n'y a plus personne
    // de connu au-delà : les cases vides disent alors ce qui reste à trouver.
    if (place.generation >= shown && shown < depth) continue;
    place.parents.forEach((id, side) => {
      if (id === null) {
        unknown.push({
          key: `${place.generation + 1}:${2 * place.slot + side}`,
          generation: place.generation + 1,
          slot: 2 * place.slot + side,
          child: person,
          parent: side === 0 ? "father" : "mother",
        });
      } else if (place.generation < shown) {
        partnerLinks.push({ union: place.main.union, person: id });
      }
    });
    if (place.main && place.generation < shown) {
      childLinks.push({ union: place.main.union, child: place.person });
    }
  }
  return { cards, unknown, childLinks, partnerLinks, depth, shown };
}
