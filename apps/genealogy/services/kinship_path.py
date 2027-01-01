"""Le lien de parenté entre deux personnes : sa nature, sa phrase et le chemin qui le prouve.

Les règles de recherche sont dans :mod:`apps.genealogy.kinship`, les noms dans
:mod:`apps.genealogy.kinship_names` ; ce module charge les données et assemble la réponse.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.genealogy import kinship_names
from apps.genealogy.kinship import Graph, Hop, HopType
from apps.genealogy.models import Event, Filiation, Person, Union
from apps.genealogy.services.common import known_partner_ids, load_main_events


@dataclass(frozen=True)
class KinshipLink:
    """Un des liens qui unissent deux personnes."""

    kind: str  # "partner", "blood" ou "alliance"
    label: str  # « femme », « grand-tante », « cousine germaine du mari »
    ancestors: tuple[int, ...] = ()  # ancêtres communs d'un lien de sang


@dataclass(frozen=True)
class KinshipStep:
    """Une étape du chemin : une personne, ou le couple des parents communs ; et ce
    qu'elle est pour la précédente (``None`` au départ)."""

    people: tuple[Person, ...]
    relation: str | None


@dataclass
class Kinship:
    """Comment ``person`` est liée à ``other``.

    - ``kind`` : la nature du lien le plus direct : ``"same"`` (la même personne),
      ``"partner"`` (conjoints), ``"blood"`` (ancêtres communs, adoption comprise),
      ``"alliance"`` ou ``"none"`` (aucun lien connu) ;
    - ``sentence`` : la phrase française qui dit tous les liens ;
    - ``links`` : les liens, le plus direct d'abord (plusieurs pour des cousins mariés) ;
    - ``chain`` : le chemin du lien le plus direct, de ``person`` à ``other`` ;
    - ``people``, ``unions``, ``filiations`` : les personnes, unions et filiations de ce
      chemin, partenaires des unions traversées compris ; événements principaux chargés.
    """

    person: Person
    other: Person
    kind: str
    sentence: str
    links: list[KinshipLink] = field(default_factory=list)
    chain: list[KinshipStep] = field(default_factory=list)
    people: dict[int, Person] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)


def kinship_between(person: Person, other: Person) -> Kinship:
    """Le lien de parenté entre deux personnes (#64).

    Le sang (et l'adoption) passe avant l'alliance ; des conjoints qui sont aussi parents
    ont les deux liens, et le chemin est le plus direct. Les règles de recherche sont dans
    :mod:`apps.genealogy.kinship`, les noms dans :mod:`apps.genealogy.kinship_names`.

    Deux requêtes chargent tous les liens de la base, réduits à leurs identifiants, puis
    cinq au plus les personnes, unions et événements du chemin.
    """
    if person.pk == other.pk:
        load_main_events([person])
        return Kinship(
            person=person,
            other=person,
            kind="same",
            sentence="Il s'agit de la même personne.",
            chain=[KinshipStep((person,), None)],
            people={person.pk: person},
        )

    graph = Graph(
        {pk: (a, b) for pk, a, b in Union.objects.values_list("pk", "partner1_id", "partner2_id")},
        Filiation.objects.values_list("child_id", "union_id", "kind"),
    )
    spouses = graph.spouse_unions(person.pk, other.pk)
    blood = graph.blood_links(person.pk, other.pk)
    path: tuple[Hop, ...] = ()
    alliance = False
    if spouses:
        path = (Hop(HopType.PARTNER, other.pk, spouses[-1]),)
    elif blood:
        path = blood[0].path
    else:
        found = graph.shortest_path(person.pk, other.pk)
        if found is not None:
            path, alliance = found, True

    people, unions, divorced = _load_path(graph, person, other, path)

    def union_term(pk: int) -> kinship_names.Term:
        return kinship_names.partner_term(unions[pk].kind, divorced=pk in divorced)

    subject = people[person.pk]
    target = people[other.pk]
    links: list[KinshipLink] = []
    phrases: list[str] = []
    if spouses:
        term = union_term(spouses[-1])
        links.append(KinshipLink("partner", term.noun(subject.sex)))
        phrases.append(term.definite(subject.sex))
    for link in blood:
        term = kinship_names.blood_term(link.up, link.down, half=link.half, adoptive=link.adoptive)
        label = term.noun(subject.sex)
        # Deux branches qui donnent le même nom (doubles cousins) : dit une seule fois.
        if any(existing.label == label for existing in links):
            continue
        links.append(KinshipLink("blood", label, link.ancestors))
        phrases.append(term.definite(subject.sex))

    precise = True
    if alliance:
        parts = kinship_names.segments(graph, person.pk, path)
        term, precise = kinship_names.alliance_term(
            parts,
            {pk: p.sex for pk, p in people.items()},
            {part.union: union_term(part.union) for part in parts if part.kind == "partner"},
        )
        links.append(KinshipLink("alliance", term.noun(subject.sex)))
        phrases.append(term.definite(subject.sex))

    if not links:
        sentence = f"Aucun lien connu entre {subject} et {target}."
    elif not precise:
        sentence = f"{subject} et {target} sont liés par alliance."
    else:
        said = " et aussi ".join(phrases)
        sentence = f"{subject} est {said} {kinship_names.of_name(str(target))}."

    result = Kinship(
        person=subject,
        other=target,
        kind=links[0].kind if links else "none",
        sentence=sentence,
        links=links,
    )
    if not links:
        return result

    result.chain = [KinshipStep((subject,), None)]
    filiations: dict[tuple[int, int], Filiation] = {}
    for hop in path:
        step = kinship_names.hop_term(
            hop, union_kind=unions[hop.union].kind, divorced=hop.union in divorced
        )
        reached = people[hop.person]
        relation = step.noun(reached.sex)
        couple = graph.partners(hop.union) if hop.type == HopType.SIBLING else []
        if couple:
            # Frères et sœurs de parents connus : le chemin passe par le couple, puis
            # redescend vers l'enfant.
            result.chain.append(KinshipStep(tuple(people[pk] for pk in couple), "parents"))
            down = Hop(HopType.CHILD, hop.person, hop.union, hop.filiations[1:])
            relation = kinship_names.hop_term(down, union_kind="").noun(reached.sex)
        result.chain.append(KinshipStep((reached,), relation))
        result.unions[hop.union] = unions[hop.union]
        for child, kind in hop.filiations:
            filiations[child, hop.union] = Filiation(child_id=child, union_id=hop.union, kind=kind)
    result.filiations = list(filiations.values())
    shown = {p.pk for step in result.chain for p in step.people}
    for union in result.unions.values():
        shown.update(known_partner_ids(union))
    result.people = {pk: people[pk] for pk in sorted(shown)}
    return result


def _load_path(
    graph: Graph, person: Person, other: Person, path: tuple[Hop, ...]
) -> tuple[dict[int, Person], dict[int, Union], set[int]]:
    """Les personnes et unions d'un chemin (partenaires compris), événements principaux
    chargés, et les unions rompues par un divorce. Cinq requêtes au plus."""
    union_ids = {hop.union for hop in path}
    person_ids = {person.pk, other.pk, *(hop.person for hop in path)}
    for pk in union_ids:
        person_ids.update(graph.partners(pk))

    people = {p.pk: p for p in Person.objects.with_main_events().filter(pk__in=person_ids)}
    unions: dict[int, Union] = {}
    divorced: set[int] = set()
    if union_ids:
        unions = {u.pk: u for u in Union.objects.with_main_events().filter(pk__in=union_ids)}
        divorced = set(
            Event.objects.filter(kind=Event.Kind.DIVORCE, union_id__in=union_ids).values_list(
                "union_id", flat=True
            )
        )
    return people, unions, divorced
