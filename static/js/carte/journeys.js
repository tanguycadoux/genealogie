// Migrations (#19) : des lieux et événements de GET /api/v1/carte (voir places.js) aux
// parcours des personnes, puis à ce qu'il faut dessiner, pour toute la période ou pour
// une année. Sans Leaflet ni DOM.

/** Sans décès connu, une personne n'est plus placée au-delà de cet âge. */
const MAX_AGE = 100;
/** Années pendant lesquelles un déplacement reste mis en évidence. */
export const RECENT_YEARS = 10;

/** Année d'une date du contrat ; null si absente ou non interprétée. */
function yearOf(date) {
  const year = date?.interpreted ? date.text.match(/\d{3,4}/)?.[0] : null;
  return year ? Number(year) : null;
}

const BIRTHS = ["birth", "baptism"];

/**
 * Les parcours : `[{ person, steps, loose, from, to }]`, un par personne qui a au moins
 * un événement localisé, daté ou non, hors inhumation (ce n'est pas un déplacement de
 * son vivant).
 *
 * `steps` : ses étapes dans l'ordre (`{ place, year, at, event }`). Les événements datés
 * sont en ordre chronologique ; sans date, une naissance ou un baptême vient en premier
 * et un décès en dernier. `year` est l'année de l'événement (null si inconnue), `at`
 * celle à partir de laquelle l'étape compte quand on choisit une année. `loose` : les
 * autres événements sans date, qu'on ne sait pas ordonner. `from` et `to` : les années
 * pendant lesquelles elle est placée sur la carte ; null si rien ne permet de la dater.
 */
export function journeys(places, thisYear) {
  const byPerson = new Map();
  const events = places.flatMap(({ place, events: list }) => list.map((event) => ({ place, event })));
  for (const { place, event } of events) {
    if (event.kind === "burial") continue;
    const year = yearOf(event.date);
    for (const person of event.subjects) {
      if (!byPerson.has(person.id)) byPerson.set(person.id, { person, all: [] });
      byPerson.get(person.id).all.push({ place, year, event });
    }
  }
  return [...byPerson.values()].map(({ person, all }) => {
    // La réponse est en ordre chronologique, que le classement par lieu a mélangé.
    const dated = all.filter((step) => step.year !== null);
    dated.sort((a, b) => a.event.date.sort - b.event.date.sort || a.event.id - b.event.id);
    const undated = all.filter((step) => step.year === null).sort((a, b) => a.event.id - b.event.id);
    const has = (kinds) => dated.some((step) => kinds.includes(step.event.kind));
    const birth = has(BIRTHS)
      ? undefined
      : (undated.find((step) => step.event.kind === "birth") ??
        undated.find((step) => step.event.kind === "baptism"));
    const death = has(["death"]) ? undefined : undated.find((step) => step.event.kind === "death");

    const born = yearOf(person.birth?.date);
    const died = yearOf(person.death?.date);
    const known = [born, died, ...dated.map((step) => step.year)].filter((year) => year !== null);
    let from = null;
    let to = null;
    if (known.length) {
      from = Math.min(...known);
      const last = Math.max(...known);
      // Décès connu mais sans date : on s'arrête à la dernière année connue.
      to = died ?? (person.death ? last : Math.max(last, from + MAX_AGE));
      to = Math.min(to, thisYear);
    }

    const steps = [
      ...(birth ? [{ ...birth, at: from }] : []),
      ...dated.map((step) => ({ ...step, at: step.year })),
      ...(death ? [{ ...death, at: to }] : []),
    ];
    const loose = undated.filter((step) => step !== birth && step !== death);
    return { person, steps, loose, from, to };
  });
}

/** Années couvertes par les parcours datables : `{ min, max }` ; null s'il n'y en a pas. */
export function yearRange(list) {
  const dated = list.filter((journey) => journey.from !== null);
  if (!dated.length) return null;
  return {
    min: Math.min(...dated.map((journey) => journey.from)),
    max: Math.max(...dated.map((journey) => journey.to)),
  };
}

// Filiations qui disent d'où venaient les parents : pas les adoptions ni les accueils.
const BIRTH_KINDS = ["biological", "unknown"];

/**
 * Où était un parent à la naissance de son enfant : sa dernière étape datée jusqu'à
 * `year` ; à défaut, sa naissance non datée ou un lieu sans date. Sans année (naissance
 * non datée), sa dernière étape datée de son vivant, à titre indicatif. Undefined si
 * aucun de ces lieux n'est connu.
 */
function whereabouts({ steps, loose }, year) {
  const dated = steps.filter((step) =>
    step.year === null ? false : year === null ? step.event.kind !== "death" : step.year <= year,
  );
  const undatedBirth = steps.find((step) => step.year === null && BIRTHS.includes(step.event.kind));
  return dated.at(-1) ?? undatedBirth ?? loose.at(-1);
}

/**
 * Les liens parents → enfants : `[{ from, to, child, parent, year, at }]`, du dernier lieu
 * connu d'un parent à la naissance (ou au baptême) de son enfant, quand il diffère du
 * lieu de naissance. `filiations` : celles de la réponse de l'API.
 */
export function births(list, filiations) {
  const byPerson = new Map(list.map((journey) => [journey.person.id, journey]));
  const links = [];
  for (const { child: childId, parents, kind } of filiations) {
    const child = byPerson.get(childId);
    if (!child || !BIRTH_KINDS.includes(kind)) continue;
    const birth =
      child.steps.find((step) => step.event.kind === "birth") ??
      child.steps.find((step) => step.event.kind === "baptism");
    if (!birth) continue;
    // Naissance non datée : la première année connue de l'enfant, s'il y en a une, la borne.
    const bound = birth.year ?? child.from;
    for (const parentId of parents) {
      const parent = byPerson.get(parentId);
      const last = parent && whereabouts(parent, bound);
      if (!last || last.place.id === birth.place.id) continue;
      links.push({
        from: last.place,
        to: birth.place,
        child: child.person,
        parent: parent.person,
        year: birth.year,
        at: birth.at,
      });
    }
  }
  return links;
}

/**
 * Ce qu'il faut dessiner, pour toute la période (`year` null) ou à une année :
 * `{ places, moves, people, moveCount }`.
 *
 * `places` : `[{ place, events, people }]` ; `people` compte les personnes passées par le
 * lieu, ou présentes l'année donnée, et `events` sont leurs événements à montrer.
 * `moves` : les trajets, réunis par couple de lieux (`{ from, to, list, recent, root }`,
 * `list` : `{ person, year }`). `births` : les liens de `links` (voir births), réunis de
 * même (`list` : `{ child, parent, year }`).
 */
export function snapshot(list, year, rootId = null, links = []) {
  const places = new Map();
  const moves = new Map();
  let people = 0;
  let moveCount = 0;

  function entry(place) {
    if (!places.has(place.id)) {
      places.set(place.id, { place, events: new Map(), people: new Set() });
    }
    return places.get(place.id);
  }

  /** L'événement, avec pour sujets les seules personnes montrées à ce lieu. */
  function add(place, event, person) {
    const target = entry(place);
    target.people.add(person.id);
    if (!target.events.has(event.id)) target.events.set(event.id, { ...event, subjects: [] });
    target.events.get(event.id).subjects.push(person);
  }

  for (const { person, steps, loose, from, to } of list) {
    const past = year === null ? steps : steps.filter((step) => step.at !== null && step.at <= year);
    for (let i = 1; i < past.length; i += 1) {
      const start = past[i - 1].place;
      const end = past[i].place;
      if (start.id === end.id) continue;
      const key = `${start.id}-${end.id}`;
      if (!moves.has(key)) {
        moves.set(key, { from: start, to: end, list: [], recent: false, root: false });
      }
      const move = moves.get(key);
      move.list.push({ person, year: past[i].year });
      const when = past[i].year;
      if (year !== null && when !== null && year - when <= RECENT_YEARS) move.recent = true;
      if (person.id === rootId) move.root = true;
      // Les lieux d'un trajet restent marqués, même quittés.
      entry(start);
      entry(end);
      moveCount += 1;
    }
    if (year === null) {
      for (const step of [...steps, ...loose]) add(step.place, step.event, person);
      people += 1;
    } else if (past.length && year >= from && year <= to) {
      const here = past.at(-1);
      add(here.place, here.event, person);
      people += 1;
    }
  }

  const born = new Map();
  for (const { from, to, child, parent, year: birth, at } of links) {
    if (year !== null && (at === null || at > year)) continue;
    const key = `${from.id}-${to.id}`;
    if (!born.has(key)) born.set(key, { from, to, list: [], recent: false, root: false });
    const link = born.get(key);
    link.list.push({ child, parent, year: birth });
    if (year !== null && birth !== null && year - birth <= RECENT_YEARS) link.recent = true;
    if (child.id === rootId || parent.id === rootId) link.root = true;
    entry(from);
    entry(to);
  }

  return {
    births: [...born.values()],
    places: [...places.values()].map(({ place, events, people: there }) => ({
      place,
      people: there.size,
      events: [...events.values()].sort(
        (a, b) => (a.date?.sort ?? Infinity) - (b.date?.sort ?? Infinity) || a.id - b.id,
      ),
    })),
    moves: [...moves.values()],
    people,
    moveCount,
    undated: list.filter((journey) => journey.from === null).length,
  };
}
