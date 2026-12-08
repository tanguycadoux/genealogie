// Barres de vie de la frise : ce que les dates d'une personne permettent de dessiner,
// et rien de plus. Aucune dépendance (ni D3, ni DOM). Les temps sont des années
// décimales (1850.5 : milieu de 1850).
//
// Début : la naissance (ou à défaut le baptême) ; fin : le décès (ou à défaut
// l'inhumation). Chaque extrémité est un intervalle [from, to] :
// - bornes connues (date exacte, « vers », « entre ») : l'intervalle est l'incertitude ;
// - « sharp » : intervalle d'un mois au plus (date au jour ou au mois) ;
// - « open » : une seule borne (« avant », « après »), ou aucune date utilisable : le
//   dessin s'estompe en pointillés sur OPEN_YEARS, sans prétendre savoir où il finit.
//
// Fin (`end.status`) :
// - « dated » : un décès (ou une inhumation) daté ;
// - « dead » : un décès (ou une inhumation) est connu, sans date utilisable : pointillés
//   après le dernier moment où on la sait en vie (événement, mariage, naissance d'un
//   enfant), terminés par « †? » ;
// - « alive » : ni décès ni inhumation connus : la personne est considérée comme en vie,
//   barre pleine jusqu'à aujourd'hui, quelle que soit sa date de naissance.

/** Longueur dessinée d'une extrémité ouverte (borne inconnue), en années. */
export const OPEN_YEARS = 10;
/** Écart supposé entre deux générations, pour placer une personne sans aucune date. */
const GENERATION_YEARS = 28;
/** Longueur de la barre d'une personne sans aucune date. */
const UNDATED_YEARS = 30;
const SHARP_YEARS = 0.1;

/** « 1850-07-01 » en année décimale ; null si absent. */
export function yearOf(iso) {
  if (!iso) return null;
  const [year, month, day] = iso.split("-").map(Number);
  return year + (month - 1 + (day - 1) / 31) / 12;
}

export function today() {
  const now = new Date();
  return now.getFullYear() + (now.getMonth() + now.getDate() / 31) / 12;
}

/** Bornes d'une date du contrat : { min, max } (l'une peut être null), ou null. */
export function bounds(date) {
  if (!date?.interpreted) return null;
  const min = yearOf(date.min);
  // `max` désigne le dernier jour possible : on va à la fin de ce jour.
  const max = date.max ? yearOf(date.max) + 1 / 365 : null;
  return min === null && max === null ? null : { min, max };
}

/** Une extrémité de barre d'après les bornes d'une date. */
function edge({ min, max }) {
  if (min === null) return { from: max - OPEN_YEARS, to: max, open: true, sharp: false };
  if (max === null) return { from: min, to: min + OPEN_YEARS, open: true, sharp: false };
  return { from: min, to: max, open: false, sharp: max - min <= SHARP_YEARS };
}

/** Tous les instants attestés d'une personne : ses événements datés. */
function attested(person) {
  const dates = [person.birth, person.death, ...person.events].map((event) => bounds(event?.date));
  return dates.filter(Boolean).map(({ min, max }) => min ?? max);
}

/** Année de repère d'une personne (naissance, sinon d'après ses événements) ; null sinon. */
function knownAnchor(person) {
  const born = bounds(person.birth?.date);
  if (born) return born.min !== null && born.max !== null ? (born.min + born.max) / 2 : (born.min ?? born.max);
  const known = attested(person);
  if (!known.length) return null;
  const died = bounds(person.death?.date);
  // Sans naissance : le premier événement connu, qu'on précède d'une génération s'il
  // s'agit du décès seul.
  const first = Math.min(...known);
  const onlyDeath = died && first === (died.min ?? died.max);
  return onlyDeath ? first - 2 * GENERATION_YEARS : first;
}

/**
 * Repère de chaque personne (Map id → année) : celui de ses dates, sinon déduit des
 * proches (parent + une génération, enfant − une génération, conjoint). `estimated`
 * contient les personnes sans aucune date, placées de cette façon. Renvoie aussi
 * `undatable` : vrai si personne n'a de date (l'axe n'a alors pas de sens).
 */
export function anchors({ persons, unions, filiations }) {
  const years = new Map();
  for (const person of persons) {
    const year = knownAnchor(person);
    if (year !== null) years.set(person.id, year);
  }
  const undatable = years.size === 0;
  const estimated = new Set(persons.filter((person) => !years.has(person.id)).map((person) => person.id));

  const partners = new Map(unions.map((union) => [union.id, union.partners.filter((id) => id !== null)]));
  const links = [];
  for (const { child, union } of filiations) {
    for (const parent of partners.get(union) ?? []) {
      links.push([child, parent, GENERATION_YEARS], [parent, child, -GENERATION_YEARS]);
    }
  }
  for (const [first, second] of partners.values()) {
    if (second !== undefined) links.push([first, second, 0], [second, first, 0]);
  }
  const spread = () => {
    for (let changed = true; changed; ) {
      changed = false;
      for (const [target, source, offset] of links) {
        if (!years.has(target) && years.has(source)) {
          years.set(target, years.get(source) + offset);
          changed = true;
        }
      }
    }
  };
  spread();
  // Aucun proche daté : l'ancêtre sert de point de départ.
  for (const person of persons) {
    if (years.has(person.id)) continue;
    years.set(person.id, 1900);
    spread();
  }
  return { years, estimated, undatable };
}

/**
 * La barre de vie d'une personne : { start, end, top, bottom, undated }. `witnessed` :
 * années où on la sait en vie par ailleurs (mariages, naissances de ses enfants).
 */
export function lifeBar(person, anchor, estimated, witnessed = [], now = today()) {
  if (estimated) {
    // Jamais au-delà d'aujourd'hui : sans décès connu, la personne est en vie (barre
    // jusqu'à aujourd'hui) ; une place estimée dans le futur est ramenée en deçà.
    const bottom = person.death ? Math.min(anchor + UNDATED_YEARS, now) : now;
    const top = Math.min(anchor, bottom - OPEN_YEARS);
    return { undated: true, top, bottom, marks: [] };
  }
  const born = bounds(person.birth?.date);
  const died = bounds(person.death?.date);
  const known = attested(person);

  const start = born
    ? edge(born)
    : { from: anchor - OPEN_YEARS, to: anchor, open: true, sharp: false, missing: true };

  let end;
  const last = Math.max(start.to, ...known, ...witnessed);
  if (died) {
    end = { ...edge(died), status: "dated" };
  } else if (person.death) {
    end = { from: last, to: last + OPEN_YEARS, open: true, sharp: false, missing: true, status: "dead" };
  } else {
    const present = Math.max(now, last);
    end = { from: present, to: present, open: false, sharp: true, status: "alive" };
  }
  // Incertitudes qui se chevauchent (enfant mort en bas âge, « vers »…) : la partie
  // pleine se réduit à un point entre les deux, sans jamais s'inverser.
  if (start.to > end.from) {
    const middle = Math.max(start.from, Math.min(end.to, (start.to + end.from) / 2));
    start.to = middle;
    end.from = middle;
  }
  // Événements datés autres que la naissance et le décès : des repères sur la barre.
  const marks = person.events
    .filter((event) => !["birth", "baptism", "death", "burial"].includes(event.kind))
    .map((event) => ({ event, bounds: bounds(event.date) }))
    .filter((mark) => mark.bounds)
    .map(({ event, bounds: { min, max } }) => ({ event, year: min ?? max }));

  return { undated: false, start, end, top: start.from, bottom: Math.max(end.to, start.from), marks };
}
