"""Tests du chemin de parenté (services.kinship_between) : recherche et noms."""

import pytest

from apps.genealogy import kinship_names, services
from apps.genealogy.models import Event, Filiation, Person, Union

pytestmark = pytest.mark.django_db

ADOPTED = Filiation.Kind.ADOPTED
FOSTER = Filiation.Kind.FOSTER


def person(name: str, sex: str) -> Person:
    return Person.objects.create(given_names=name, sex=sex)


def union(partner1, partner2, *kids, kind=Union.Kind.MARRIAGE, filiation="biological") -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2, kind=kind)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u, kind=filiation)
    return u


@pytest.fixture
def family():
    """Arrière-grands-parents Aïeul et Aïeule : Gp et Grandtante. Gp et Gm : Jean et Tante.
    Jean et Marie : Paul et Léa ; Jean et Claire : Tom. Paul et Anne (union libre) : Zoé.
    Tante et Oncle : Cousine, mariée à Chéri. Anne a un frère, Frère (parents Ap, Am).
    Grandtante a Petitcousin."""
    sexes = {
        "M": "Aïeul Gp Jean Oncle Paul Tom Chéri Ap Frère Petitcousin",
        "F": "Aïeule Grandtante Gm Tante Marie Claire Léa Anne Zoé Cousine Am",
    }
    p = {name: person(name, sex) for sex, names in sexes.items() for name in names.split()}
    union(p["Aïeul"], p["Aïeule"], p["Gp"], p["Grandtante"])
    union(None, p["Grandtante"], p["Petitcousin"])
    union(p["Gp"], p["Gm"], p["Jean"], p["Tante"])
    union(p["Jean"], p["Marie"], p["Paul"], p["Léa"])
    union(p["Jean"], p["Claire"], p["Tom"])
    union(p["Oncle"], p["Tante"], p["Cousine"])
    union(p["Chéri"], p["Cousine"])
    union(p["Ap"], p["Am"], p["Anne"], p["Frère"])
    union(p["Paul"], p["Anne"], p["Zoé"], kind=Union.Kind.COHABITATION)
    return p


def sentence(p, first: str, second: str) -> str:
    return services.kinship_between(p[first], p[second]).sentence


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("Jean", "Paul", "Jean est le père de Paul."),
        ("Paul", "Jean", "Paul est le fils de Jean."),
        ("Aïeule", "Zoé", "Aïeule est l'arrière-arrière-grand-mère de Zoé."),
        ("Léa", "Paul", "Léa est la sœur de Paul."),
        ("Tom", "Léa", "Tom est le demi-frère de Léa."),
        ("Tante", "Paul", "Tante est la tante de Paul."),
        ("Paul", "Tante", "Paul est le neveu de Tante."),
        ("Grandtante", "Paul", "Grandtante est la grand-tante de Paul."),
        ("Grandtante", "Jean", "Grandtante est la tante de Jean."),
        ("Paul", "Cousine", "Paul est le cousin germain de Cousine."),
        ("Petitcousin", "Jean", "Petitcousin est le cousin germain de Jean."),
        ("Petitcousin", "Paul", "Petitcousin est l'oncle à la mode de Bretagne de Paul."),
        ("Anne", "Paul", "Anne est la compagne de Paul."),
        ("Anne", "Jean", "Anne est la belle-fille de Jean."),
        ("Chéri", "Tante", "Chéri est le gendre de Tante."),
        ("Claire", "Paul", "Claire est la belle-mère de Paul."),
        ("Frère", "Paul", "Frère est le beau-frère de Paul."),
        ("Ap", "Paul", "Ap est le beau-père de Paul."),
        ("Chéri", "Paul", "Chéri est le mari de la cousine germaine de Paul."),
        ("Frère", "Jean", "Frère est le frère de la compagne du fils de Jean."),
    ],
)
def test_sentences(family, first, second, expected):
    assert sentence(family, first, second) == expected


@pytest.mark.parametrize(
    ("first", "second", "there", "back"),
    [
        ("Anne", "Jean", "la belle-fille", "le beau-père"),
        ("Anne", "Léa", "la belle-sœur", "la belle-sœur"),
        ("Claire", "Paul", "la belle-mère", "le beau-fils"),
        ("Oncle", "Paul", "l'oncle par alliance", "le neveu par alliance"),
        ("Anne", "Tante", "la nièce par alliance", "la tante par alliance"),
    ],
)
def test_alliances_are_named_both_ways(family, first, second, there, back):
    assert sentence(family, first, second) == f"{first} est {there} {of(second)}."
    assert sentence(family, second, first) == f"{second} est {back} {of(first)}."


def of(name: str) -> str:
    return kinship_names.of_name(name)


def chain(result) -> list[tuple[str, str | None]]:
    return [(" et ".join(p.given_names for p in s.people), s.relation) for s in result.chain]


def test_path_of_a_blood_link(family):
    result = services.kinship_between(family["Paul"], family["Cousine"])

    assert result.kind == "blood"
    # Les deux grands-parents sont communs : le chemin passe par leur couple.
    assert chain(result) == [
        ("Paul", None),
        ("Jean", "père"),
        ("Gp et Gm", "parents"),
        ("Tante", "fille"),
        ("Cousine", "fille"),
    ]
    assert {family["Gp"].pk, family["Gm"].pk} == set(result.links[0].ancestors)
    # Les partenaires des unions traversées accompagnent le chemin.
    assert {p.given_names for p in result.people.values()} == {
        "Paul", "Marie", "Jean", "Gp", "Gm", "Tante", "Oncle", "Cousine",
    }  # fmt: skip
    assert len(result.filiations) == 4


def test_married_cousins_have_both_links_and_the_shortest_path(family):
    union(family["Paul"], family["Cousine"])

    result = services.kinship_between(family["Cousine"], family["Paul"])

    assert result.sentence == "Cousine est la femme et aussi la cousine germaine de Paul."
    assert [(link.kind, link.label) for link in result.links] == [
        ("partner", "femme"),
        ("blood", "cousine germaine"),
    ]
    assert chain(result) == [("Cousine", None), ("Paul", "mari")]


def test_half_siblings_go_through_their_common_parent(family):
    result = services.kinship_between(family["Tom"], family["Léa"])

    assert chain(result) == [("Tom", None), ("Jean", "père"), ("Léa", "fille")]


def test_divorce(family):
    u = Union.objects.get(partner1=family["Chéri"])
    Event.objects.create(kind=Event.Kind.DIVORCE, union=u)

    assert sentence(family, "Chéri", "Cousine") == "Chéri est l'ex-mari de Cousine."


def test_adoption_is_a_family_link():
    mother, adopted, born = person("Mère", "F"), person("Ana", "F"), person("Bob", "M")
    u = union(mother, None, born)
    Filiation.objects.create(child=adopted, union=u, kind=ADOPTED)

    assert sentence({"a": adopted, "b": born}, "a", "b") == "Ana est la sœur par adoption de Bob."


def test_fostering_counts_only_as_alliance():
    mother, foster, born = person("Mère", "F"), person("Ana", "F"), person("Bob", "M")
    u = union(mother, None, born)
    Filiation.objects.create(child=foster, union=u, kind=FOSTER)

    result = services.kinship_between(foster, born)

    assert result.kind == "alliance"
    assert result.sentence == "Ana est l'enfant accueillie de la mère de Bob."


def test_blood_wins_over_a_shorter_alliance():
    """Deux cousins dont les conjoints sont frère et sœur restent d'abord des cousins."""
    gp, f1, f2, c1, c2 = (person(n, "M") for n in ("Gp", "F1", "F2", "C1", "C2"))
    s1, s2 = person("S1", "F"), person("S2", "F")
    union(gp, None, f1, f2)
    union(f1, None, c1)
    union(f2, None, c2)
    union(None, None, s1, s2)
    union(c1, s1)
    union(c2, s2)

    assert sentence({"a": c1, "b": c2}, "a", "b") == "C1 est le cousin germain de C2."


def test_siblings_without_known_parents():
    a, b = person("A", "U"), person("B", "F")
    union(None, None, a, b)

    result = services.kinship_between(a, b)

    assert result.sentence == "A est frère ou sœur de B."
    assert [s.relation for s in result.chain] == [None, "sœur"]
    assert result.links[0].ancestors == ()


def test_long_alliances_are_not_spelled_out():
    people = [person(n, "M") for n in "ABCDEFGH"]
    for first, second in zip(people[::2], people[1::2], strict=True):
        union(first, second)
    for parent, child in zip(people[1::2], people[2::2], strict=False):
        union(parent, None, child)

    result = services.kinship_between(people[0], people[-1])

    assert result.sentence == "A et H sont liés par alliance."
    assert len(result.chain) == 8


def test_no_link_and_same_person(family):
    stranger = person("Inconnu", "M")

    none = services.kinship_between(stranger, family["Paul"])
    same = services.kinship_between(family["Paul"], family["Paul"])

    assert (none.kind, none.sentence, none.chain) == (
        "none",
        "Aucun lien connu entre Inconnu et Paul.",
        [],
    )
    assert (same.kind, same.sentence) == ("same", "Il s'agit de la même personne.")


def test_data_cycle_terminates():
    a, b = person("A", "M"), person("B", "M")
    union(a, None, b)
    union(b, None, a)

    assert services.kinship_between(a, b).kind == "blood"


@pytest.mark.parametrize("length", [3, 12])
def test_number_of_queries_does_not_depend_on_the_path(django_assert_max_num_queries, length):
    people = [person(str(i), "M") for i in range(length)]
    for parent, child in zip(people, people[1:], strict=False):
        union(parent, None, child)

    with django_assert_max_num_queries(7):
        result = services.kinship_between(people[0], people[-1])
    with django_assert_max_num_queries(0):
        assert [p.birth for s in result.chain for p in s.people] == [None] * length


@pytest.mark.parametrize(
    ("up", "down", "expected"),
    [
        (1, 5, "arrière-arrière-grand-oncle"),
        (4, 1, "arrière-petit-neveu"),
        (3, 3, "cousin issu de germains"),
        (4, 4, "cousin au 3e degré"),
        (2, 4, "cousin germain, avec 2 générations d'écart,"),
    ],
)
def test_distant_blood_names(up, down, expected):
    assert kinship_names.blood_term(up, down).noun("M") == expected


def test_names_agree_with_unknown_sex():
    assert kinship_names.blood_term(1, 2).noun("U") == "oncle ou tante"
    assert kinship_names.blood_term(0, 9).noun("X") == "ancêtre à la 9e génération"
    assert kinship_names.of_name("Anne") == "d'Anne"
