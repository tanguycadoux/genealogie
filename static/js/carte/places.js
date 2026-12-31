// Données de la carte : de la réponse de GET /api/v1/carte aux lieux à dessiner, chacun
// avec ses événements. Sans D3, Leaflet ni DOM.

/** Intitulés des rôles d'un participant à un événement (contrat : Participant). */
const ROLES = {
  witness: "témoin",
  godfather: "parrain",
  godmother: "marraine",
  informant: "déclarant",
  officiant: "officiant",
  other: "présent",
};

/**
 * Les lieux de la carte : `[{ place, events }]`, où chaque événement porte `subjects`
 * (personnes dont c'est l'événement : une, ou les partenaires connus d'une union) et
 * `others` (autres participants, avec leur rôle). `events` reste en ordre
 * chronologique, comme dans la réponse.
 */
export function placesWithEvents(data) {
  const persons = new Map(data.persons.map((person) => [person.id, person]));
  const unions = new Map(data.unions.map((union) => [union.id, union]));
  const places = new Map(data.places.map((place) => [place.id, { place, events: [] }]));

  for (const event of data.events) {
    const subjects =
      event.person !== null ? [event.person] : (unions.get(event.union)?.partners ?? []);
    places.get(event.located_at)?.events.push({
      ...event,
      subjects: subjects.map((id) => persons.get(id)).filter(Boolean),
      others: event.participants
        .map(({ person, role, description }) => ({
          person: persons.get(person),
          role: description || (ROLES[role] ?? ROLES.other),
        }))
        .filter((participant) => participant.person),
    });
  }
  return [...places.values()];
}

/**
 * Les lieux des seules personnes `ids` (le chemin de parenté) : les événements dont elles
 * sont le sujet, ceux de leurs unions compris. Un lieu sans un tel événement disparaît.
 */
export function placesOfPersons(data, ids) {
  return placesWithEvents(data)
    .map(({ place, events }) => ({
      place,
      events: events.filter((event) => event.subjects.some((person) => ids.has(person.id))),
    }))
    .filter(({ events }) => events.length);
}
