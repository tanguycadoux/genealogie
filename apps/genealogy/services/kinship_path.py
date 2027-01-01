"""Le lien de parenté entre deux personnes : sa nature, sa phrase et le chemin qui le prouve.

Les règles de recherche sont dans :mod:`apps.genealogy.kinship`, les noms dans
:mod:`apps.genealogy.kinship_names` ; ce module charge les données et assemble la réponse.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.genealogy import kinship_names
from apps.genealogy.kinship import BloodLink, Graph, Hop, HopType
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
    ont les deux liens, et le chemin est le plus direct.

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
    found = _find_links(graph, person.pk, other.pk)
    loaded = _load_path(graph, person, other, found.path)
    subject, target = loaded.people[person.pk], loaded.people[other.pk]
    named, precise = _name_links(graph, found, loaded, subject)
    result = Kinship(
        person=subject,
        other=target,
        kind=named[0].link.kind if named else "none",
        sentence=_sentence(subject, target, [n.phrase for n in named], precise=precise),
        links=[n.link for n in named],
    )
    if named:
        _fill_path(result, graph, found.path, loaded)
    return result


@dataclass(frozen=True)
class _Found:
    """Ce qui relie deux personnes, en identifiants : les unions où elles sont conjointes,
    leurs liens de sang, et le chemin du lien le plus direct (vide si aucun lien)."""

    spouses: list[int]
    blood: list[BloodLink]
    path: tuple[Hop, ...]

    @property
    def by_alliance(self) -> bool:
        return bool(self.path) and not self.spouses and not self.blood


def _find_links(graph: Graph, person: int, other: int) -> _Found:
    spouses = graph.spouse_unions(person, other)
    blood = graph.blood_links(person, other)
    if spouses:
        path = (Hop(HopType.PARTNER, other, spouses[-1]),)
    elif blood:
        path = blood[0].path
    else:
        path = graph.shortest_path(person, other) or ()
    return _Found(spouses, blood, path)


@dataclass(frozen=True)
class _Loaded:
    """Les personnes et les unions d'un chemin, par clé, et les unions rompues par un
    divorce."""

    people: dict[int, Person]
    unions: dict[int, Union]
    divorced: set[int]

    def union_term(self, pk: int) -> kinship_names.Term:
        return kinship_names.partner_term(self.unions[pk].kind, divorced=pk in self.divorced)


@dataclass(frozen=True)
class _NamedLink:
    link: KinshipLink
    phrase: str  # « la grand-tante » : ce que la phrase en dit


def _name_links(
    graph: Graph, found: _Found, loaded: _Loaded, subject: Person
) -> tuple[list[_NamedLink], bool]:
    """Les liens nommés, le plus direct d'abord, et si leur nom est précis (une alliance
    trop lointaine n'en a pas)."""

    def named(kind: str, term: kinship_names.Term, ancestors: tuple[int, ...] = ()) -> _NamedLink:
        link = KinshipLink(kind, term.noun(subject.sex), ancestors)
        return _NamedLink(link, term.definite(subject.sex))

    if found.by_alliance:
        parts = kinship_names.segments(graph, subject.pk, found.path)
        term, precise = kinship_names.alliance_term(
            parts,
            {pk: p.sex for pk, p in loaded.people.items()},
            {part.union: loaded.union_term(part.union) for part in parts if part.kind == "partner"},
        )
        return [named("alliance", term)], precise

    result = [named("partner", loaded.union_term(pk)) for pk in found.spouses[-1:]]
    for blood in found.blood:
        term = kinship_names.blood_term(
            blood.up, blood.down, half=blood.half, adoptive=blood.adoptive
        )
        new = named("blood", term, blood.ancestors)
        # Deux branches qui donnent le même nom (doubles cousins) : dit une seule fois.
        if all(known.link.label != new.link.label for known in result):
            result.append(new)
    return result, True


def _sentence(subject: Person, target: Person, phrases: list[str], *, precise: bool) -> str:
    if not phrases:
        return f"Aucun lien connu entre {subject} et {target}."
    if not precise:
        return f"{subject} et {target} sont liés par alliance."
    return f"{subject} est {' et aussi '.join(phrases)} {kinship_names.of_name(str(target))}."


def _fill_path(result: Kinship, graph: Graph, path: tuple[Hop, ...], loaded: _Loaded) -> None:
    """Remplit le chemin de ``result`` : ses étapes nommées, et les personnes, unions et
    filiations qu'il traverse."""
    people, unions = loaded.people, loaded.unions
    result.chain = [KinshipStep((result.person,), None)]
    filiations: dict[tuple[int, int], Filiation] = {}
    for hop in path:
        result.chain.extend(_hop_steps(graph, hop, loaded))
        result.unions[hop.union] = unions[hop.union]
        for child, kind in hop.filiations:
            filiations[child, hop.union] = Filiation(child_id=child, union_id=hop.union, kind=kind)
    result.filiations = list(filiations.values())
    shown = {p.pk for step in result.chain for p in step.people}
    for union in result.unions.values():
        shown.update(known_partner_ids(union))
    result.people = {pk: people[pk] for pk in sorted(shown)}


def _hop_steps(graph: Graph, hop: Hop, loaded: _Loaded) -> list[KinshipStep]:
    """Une étape par pas ; deux pour des frères et sœurs de parents connus : le chemin
    passe par le couple, puis redescend vers l'enfant."""
    reached = loaded.people[hop.person]
    couple = graph.partners(hop.union) if hop.type == HopType.SIBLING else []
    if couple:
        down = Hop(HopType.CHILD, hop.person, hop.union, hop.filiations[1:])
        relation = kinship_names.hop_term(down, union_kind="").noun(reached.sex)
        return [
            KinshipStep(tuple(loaded.people[pk] for pk in couple), "parents"),
            KinshipStep((reached,), relation),
        ]
    term = kinship_names.hop_term(
        hop, union_kind=loaded.unions[hop.union].kind, divorced=hop.union in loaded.divorced
    )
    return [KinshipStep((reached,), term.noun(reached.sex))]


def _load_path(graph: Graph, person: Person, other: Person, path: tuple[Hop, ...]) -> _Loaded:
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
    return _Loaded(people, unions, divorced)
