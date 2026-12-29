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

/**
 * Les parcours : `[{ person, steps, from, to }]`. `steps` : ses événements datés et
 * localisés, en ordre chronologique (`{ place, year, event }`), sans l'inhumation, qui
 * n'est pas un déplacement de son vivant. `from` et `to` : les années pendant lesquelles
 * elle est placée sur la carte.
 */
export function journeys(places, thisYear) {
  const byPerson = new Map();
  const events = places.flatMap(({ place, events: list }) => list.map((event) => ({ place, event })));
  for (const { place, event } of events) {
    const year = yearOf(event.date);
    if (year === null || event.kind === "burial") continue;
    for (const person of event.subjects) {
      if (!byPerson.has(person.id)) byPerson.set(person.id, { person, steps: [] });
      byPerson.get(person.id).steps.push({ place, year, event });
    }
  }
  return [...byPerson.values()].map(({ person, steps }) => {
    // La réponse est en ordre chronologique, que le classement par lieu a mélangé.
    steps.sort((a, b) => a.event.date.sort - b.event.date.sort || a.event.id - b.event.id);
    const born = yearOf(person.birth?.date);
    const died = yearOf(person.death?.date);
    const first = steps[0].year;
    const last = steps.at(-1).year;
    const from = born === null ? first : Math.min(born, first);
    // Décès connu mais sans date : on s'arrête au dernier événement.
    let to = died ?? (person.death ? last : Math.max(last, from + MAX_AGE));
    to = Math.min(to, thisYear);
    return { person, steps, from, to };
  });
}

// Filiations qui disent d'où venaient les parents : pas les adoptions ni les accueils.
const BIRTH_KINDS = ["biological", "unknown"];

/**
 * Les liens parents → enfants : `[{ from, to, child, parent, year }]`, du dernier lieu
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
    for (const parentId of parents) {
      const parent = byPerson.get(parentId);
      const last = parent?.steps.findLast((step) => step.year <= birth.year);
      if (!last || last.place.id === birth.place.id) continue;
      links.push({
        from: last.place,
        to: birth.place,
        child: child.person,
        parent: parent.person,
        year: birth.year,
      });
    }
  }
  return links;
}

/** Années couvertes par les parcours : `{ min, max }` ; null sans parcours. */
export function yearRange(list) {
  if (!list.length) return null;
  return {
    min: Math.min(...list.map((journey) => journey.from)),
    max: Math.max(...list.map((journey) => journey.to)),
  };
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

  for (const { person, steps, from, to } of list) {
    const past = year === null ? steps : steps.filter((step) => step.year <= year);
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
      if (year !== null && year - past[i].year <= RECENT_YEARS) move.recent = true;
      if (person.id === rootId) move.root = true;
      // Les lieux d'un trajet restent marqués, même quittés.
      entry(start);
      entry(end);
      moveCount += 1;
    }
    if (year === null) {
      for (const step of steps) add(step.place, step.event, person);
      people += 1;
    } else if (past.length && year >= from && year <= to) {
      const here = past.at(-1);
      add(here.place, here.event, person);
      people += 1;
    }
  }

  const born = new Map();
  for (const { from, to, child, parent, year: birth } of links) {
    if (year !== null && birth > year) continue;
    const key = `${from.id}-${to.id}`;
    if (!born.has(key)) born.set(key, { from, to, list: [], recent: false, root: false });
    const link = born.get(key);
    link.list.push({ child, parent, year: birth });
    if (year !== null && year - birth <= RECENT_YEARS) link.recent = true;
    if (child.id === rootId || parent.id === rootId) link.root = true;
    entry(from);
    entry(to);
  }

  return {
    births: [...born.values()],
    places: [...places.values()].map(({ place, events, people: there }) => ({
      place,
      people: there.size,
      events: [...events.values()].sort((a, b) => a.date.sort - b.date.sort || a.id - b.id),
    })),
    moves: [...moves.values()],
    people,
    moveCount,
  };
}
