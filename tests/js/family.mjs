// De quoi écrire une petite famille dans la forme du contrat JSON de l'API
// (apps/api/schemas.py), avec le seul nécessaire aux calculs testés.

const pad = (value) => String(value).padStart(2, "0");

/** Une date : `date(1850)` (l'année), `date(1850, 3, 1)` (le jour). */
export function date(year, month = null, day = null) {
  const min = `${year}-${pad(month ?? 1)}-${pad(day ?? 1)}`;
  const max = `${year}-${pad(month ?? 12)}-${pad(day ?? 31)}`;
  return {
    text: String(year),
    interpreted: true,
    qualifier: "exact",
    min,
    max,
    sort: Number(min.replaceAll("-", "")),
  };
}

/** Une date écrite mais non interprétée par l'application. */
export const unreadable = { text: "an VIII ?", interpreted: false, min: null, max: null, sort: null };

/** Un événement résumé, daté si `when` est donné (une année, ou une date). */
export function event(kind, when = null) {
  return { kind, date: typeof when === "number" ? date(when) : when, place: null };
}

/**
 * Une personne. `born` et `died` : une année, une date, ou `true` (connu, sans date).
 * `generations` : distances à la personne centrale (positives vers les ascendants).
 */
export function person(id, { sex = "U", born, died, generations = [0], events = [], ...rest } = {}) {
  const known = (kind, when) =>
    when === undefined ? null : event(kind, when === true ? null : when);
  return {
    id,
    display_name: `Personne ${id}`,
    given_names: `Prénom ${id}`,
    surname: "Nom",
    sex,
    birth: known("birth", born),
    death: known("death", died),
    generations,
    events,
    ...rest,
  };
}

/** Une union ; `null` pour un partenaire inconnu. */
export function union(id, partners, { kind = "marriage", married } = {}) {
  return { id, partners, kind, marriage: married === undefined ? null : event("marriage", married) };
}

/** Les filiations des enfants d'une union. */
export const children = (unionId, ids, kind = "biological") =>
  ids.map((child) => ({ child, union: unionId, kind }));

/**
 * Trois générations autour de 1, avec ce qui complique un dessin : grands-parents des deux
 * côtés, père remarié (demi-sœur 9), 1 mariée deux fois, un enfant adopté.
 *
 *     4 ═ 5      6 ═ 7
 *       │          │
 *   8 ═ 2 ════════ 3
 *   │        │
 *   9     1 ═ 10, puis 1 ═ 11
 *             │            │
 *          12, 13         14 (adoptée)
 */
export function blendedFamily() {
  return {
    root: 1,
    persons: [
      person(1, { sex: "F", born: 1900, died: 1980 }),
      person(2, { sex: "M", born: 1870, died: 1940, generations: [1] }),
      person(3, { sex: "F", born: 1875, generations: [1] }),
      person(4, { sex: "M", born: 1840, generations: [2] }),
      person(5, { sex: "F", born: 1845, generations: [2] }),
      person(6, { sex: "M", born: 1842, generations: [2] }),
      person(7, { sex: "F", generations: [2] }),
      person(8, { sex: "F", born: 1880, generations: [] }),
      person(9, { sex: "F", born: 1910, generations: [], sibling: "half" }),
      person(10, { sex: "M", born: 1898, generations: [] }),
      person(11, { sex: "M", born: 1905, generations: [] }),
      person(12, { sex: "M", born: 1922, generations: [-1] }),
      person(13, { sex: "F", born: 1925, generations: [-1] }),
      person(14, { sex: "F", born: 1935, generations: [-1] }),
    ],
    unions: [
      union(1, [4, 5]),
      union(2, [6, 7]),
      union(3, [2, 3], { married: 1898 }),
      union(4, [2, 8], { married: 1908 }),
      union(5, [1, 10], { married: 1920 }),
      union(6, [1, 11], { married: 1933 }),
    ],
    filiations: [
      ...children(1, [2]),
      ...children(2, [3]),
      ...children(3, [1]),
      ...children(4, [9]),
      ...children(5, [13, 12]),
      ...children(6, [14], "adopted"),
    ],
  };
}

/**
 * Implexe : 1 a pour parents deux cousins germains, 2 et 3, petits-enfants du même couple
 * 8 et 9.
 *
 *            8 ═ 9
 *          ┌──┴──┐
 *      4 ═ 5     6 ═ 7
 *        │         │
 *        2 ═══════ 3
 *             │
 *             1
 */
export function cousinsFamily() {
  return {
    root: 1,
    persons: [
      person(1, { born: 1900 }),
      person(2, { sex: "M", born: 1870, generations: [1] }),
      person(3, { sex: "F", born: 1872, generations: [1] }),
      person(4, { sex: "M", born: 1840, generations: [2] }),
      person(5, { sex: "F", born: 1842, generations: [2] }),
      person(6, { sex: "M", born: 1844, generations: [2] }),
      person(7, { sex: "F", born: 1846, generations: [2] }),
      person(8, { sex: "M", born: 1810, generations: [3], implex: true }),
      person(9, { sex: "F", born: 1812, generations: [3], implex: true }),
    ],
    unions: [union(1, [8, 9]), union(2, [4, 5]), union(3, [6, 7]), union(4, [2, 3])],
    filiations: [
      ...children(1, [5, 6]),
      ...children(2, [2]),
      ...children(3, [3]),
      ...children(4, [1]),
    ],
  };
}
