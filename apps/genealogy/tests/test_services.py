"""Tests des requêtes de parenté (apps.genealogy.services)."""

import pytest

from apps.genealogy import services
from apps.genealogy.models import Event, Filiation, Person, Union
from apps.genealogy.services import SiblingKind

pytestmark = pytest.mark.django_db

BIO = Filiation.Kind.BIOLOGICAL
ADOPTED = Filiation.Kind.ADOPTED
UNKNOWN = Filiation.Kind.UNKNOWN


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person, kind=BIO) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u, kind=kind)
    return u


def names(people) -> set[str]:
    return {p.given_names for p in people}


def generations(tree) -> dict[str, tuple[int, ...]]:
    return {node.person.given_names: node.generations for node in tree.nodes.values()}


# Parents, enfants, conjoints


def test_parents_with_union_and_kind():
    jean, marie, paul = person("Jean"), person("Marie"), person("Paul")
    u = union(jean, marie, paul)

    links = services.parents(paul)

    assert {(link.parent, link.union, link.kind) for link in links} == {
        (jean, u, BIO),
        (marie, u, BIO),
    }


def test_parents_skips_unknown_parent():
    marie, paul = person("Marie"), person("Paul")
    union(None, marie, paul)

    assert [link.parent for link in services.parents(paul)] == [marie]


def test_child_without_union_has_no_parents_nor_siblings():
    paul = person("Paul")

    assert services.parents(paul) == []
    assert services.siblings(paul) == []
    assert list(services.ancestors(paul).nodes) == [paul.pk]


def test_parents_biological_and_adoptive():
    jean, marie, luc, anne, paul = (person(n) for n in ("Jean", "Marie", "Luc", "Anne", "Paul"))
    union(jean, marie, paul)
    union(luc, anne, paul, kind=ADOPTED)

    by_parent = {link.parent.given_names: link.kind for link in services.parents(paul)}

    assert by_parent == {"Jean": BIO, "Marie": BIO, "Luc": ADOPTED, "Anne": ADOPTED}


def test_children_with_other_parent():
    jean, marie, claire, paul, lea = (person(n) for n in ("Jean", "Marie", "Claire", "Paul", "Léa"))
    union(jean, marie, paul)
    union(claire, jean, lea)  # Jean partenaire 2 de sa seconde union

    links = {link.child.given_names: link.other_parent for link in services.children(jean)}

    assert links == {"Paul": marie, "Léa": claire}


def test_children_with_unknown_other_parent():
    marie, paul = person("Marie"), person("Paul")
    union(marie, None, paul)

    [link] = services.children(marie)
    assert link.child == paul
    assert link.other_parent is None


def test_partners_including_unknown_and_childless():
    jean, marie, claire = person("Jean"), person("Marie"), person("Claire")
    u1 = union(jean, marie)
    u2 = union(claire, jean)
    u3 = union(jean, None)

    links = services.partners(jean)

    assert {(link.partner, link.union) for link in links} == {
        (marie, u1),
        (claire, u2),
        (None, u3),
    }


# Fratrie


def sibling_kinds(person_: Person) -> dict[str, SiblingKind]:
    return {link.sibling.given_names: link.kind for link in services.siblings(person_)}


def test_full_siblings():
    jean, marie, paul, lea = (person(n) for n in ("Jean", "Marie", "Paul", "Léa"))
    union(jean, marie, paul, lea)

    [link] = services.siblings(paul)

    assert link.sibling == lea
    assert link.kind == SiblingKind.FULL
    assert set(link.shared_parents) == {jean, marie}


def test_siblings_of_same_union_with_unknown_parents_are_full():
    paul, lea = person("Paul"), person("Léa")
    union(None, None, paul, lea)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.FULL}


def test_remarriage_gives_half_siblings():
    jean, marie, claire = person("Jean"), person("Marie"), person("Claire")
    paul, lea, tom = person("Paul"), person("Léa"), person("Tom")
    union(jean, marie, paul, lea)
    union(jean, claire, tom)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.FULL, "Tom": SiblingKind.HALF}
    assert sibling_kinds(tom) == {"Paul": SiblingKind.HALF, "Léa": SiblingKind.HALF}
    [link] = [link for link in services.siblings(paul) if link.sibling == tom]
    assert link.shared_parents == (jean,)
    assert link.shared_unions == ()


def test_half_siblings_through_mother_with_unknown_fathers():
    marie, paul, lea = person("Marie"), person("Paul"), person("Léa")
    union(marie, None, paul)
    union(None, marie, lea)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.HALF}


def test_same_two_parents_in_two_unions_are_full_siblings():
    jean, marie, paul, lea = (person(n) for n in ("Jean", "Marie", "Paul", "Léa"))
    union(jean, marie, paul)
    union(marie, jean, lea)  # remariage du même couple

    assert sibling_kinds(paul) == {"Léa": SiblingKind.FULL}


def test_step_children_are_not_siblings():
    jean, marie, claire, bob = person("Jean"), person("Marie"), person("Claire"), person("Bob")
    paul, tom = person("Paul"), person("Tom")
    union(jean, marie, paul)
    union(claire, bob, tom)
    union(jean, claire)  # Jean et Claire se remarient sans enfant commun

    assert services.siblings(paul) == []


def test_adopted_sibling():
    jean, marie, paul, lea = (person(n) for n in ("Jean", "Marie", "Paul", "Léa"))
    u = union(jean, marie, paul)
    Filiation.objects.create(child=lea, union=u, kind=ADOPTED)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.ADOPTIVE}
    assert sibling_kinds(lea) == {"Paul": SiblingKind.ADOPTIVE}


def test_adopted_child_keeps_biological_siblings():
    jean, marie, luc, anne = (person(n) for n in ("Jean", "Marie", "Luc", "Anne"))
    paul, lea, tom = person("Paul"), person("Léa"), person("Tom")
    union(jean, marie, paul, lea)
    union(luc, anne, tom)
    adoptive = Union.objects.get(partner1=luc)
    Filiation.objects.create(child=paul, union=adoptive, kind=ADOPTED)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.FULL, "Tom": SiblingKind.ADOPTIVE}


def test_sibling_through_unknown_filiation_is_uncertain():
    jean, marie, paul, lea = (person(n) for n in ("Jean", "Marie", "Paul", "Léa"))
    u = union(jean, marie, paul)
    Filiation.objects.create(child=lea, union=u, kind=UNKNOWN)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.UNCERTAIN}
    assert sibling_kinds(lea) == {"Paul": SiblingKind.UNCERTAIN}


def test_unknown_and_adopted_filiations_make_an_adoptive_sibling():
    jean, marie, paul, lea = (person(n) for n in ("Jean", "Marie", "Paul", "Léa"))
    u = union(jean, marie, paul, kind=UNKNOWN)
    Filiation.objects.create(child=lea, union=u, kind=ADOPTED)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.ADOPTIVE}


def test_half_sibling_through_unknown_filiation_is_uncertain():
    jean, marie, anne, paul, lea = (person(n) for n in ("Jean", "Marie", "Anne", "Paul", "Léa"))
    union(jean, marie, paul)
    union(jean, anne, lea, kind=UNKNOWN)

    assert sibling_kinds(paul) == {"Léa": SiblingKind.UNCERTAIN}


# Ascendants et descendants


@pytest.fixture
def three_generations():
    """Grands-parents → parents → enfants, avec un remariage à la génération 1."""
    p = {
        n: person(n)
        for n in ("Gp1", "Gm1", "Gp2", "Gm2", "Père", "Mère", "Belle-mère", "Paul", "Léa", "Tom")
    }
    union(p["Gp1"], p["Gm1"], p["Père"])
    union(p["Gp2"], p["Gm2"], p["Mère"])
    union(p["Père"], p["Mère"], p["Paul"], p["Léa"])
    union(p["Père"], p["Belle-mère"], p["Tom"])
    return p


def test_ancestors_over_several_generations(three_generations):
    tree = services.ancestors(three_generations["Paul"])

    assert generations(tree) == {
        "Paul": (0,),
        "Père": (1,),
        "Mère": (1,),
        "Gp1": (2,),
        "Gm1": (2,),
        "Gp2": (2,),
        "Gm2": (2,),
    }
    assert len(tree.unions) == 3
    assert len(tree.filiations) == 3
    assert not any(node.is_implex for node in tree.nodes.values())
    assert names(tree.by_generation()[2]) == {"Gp1", "Gm1", "Gp2", "Gm2"}


def test_ancestors_limited_in_generations(three_generations):
    tree = services.ancestors(three_generations["Paul"], generations=1)

    assert generations(tree) == {"Paul": (0,), "Père": (1,), "Mère": (1,)}
    assert len(tree.filiations) == 1

    assert list(services.ancestors(three_generations["Paul"], generations=0).nodes) == [
        three_generations["Paul"].pk
    ]


def test_negative_generations_are_refused(three_generations):
    with pytest.raises(ValueError, match="positif"):
        services.ancestors(three_generations["Paul"], generations=-1)


def test_descendants_over_several_generations(three_generations):
    tree = services.descendants(three_generations["Gp1"])

    assert generations(tree) == {"Gp1": (0,), "Père": (1,), "Paul": (2,), "Léa": (2,), "Tom": (2,)}
    # Les conjoints sont portés par les unions, pas par les nœuds.
    partners = {p.given_names for u in tree.unions.values() for p in (u.partner1, u.partner2)}
    assert {"Gm1", "Mère", "Belle-mère"} <= partners
    assert len(tree.filiations) == 4


def test_descendants_include_childless_unions():
    jean, marie = person("Jean"), person("Marie")
    u = union(jean, marie)

    tree = services.descendants(jean)

    assert list(tree.unions.values()) == [u]
    assert tree.filiations == []


def test_descendants_limited_in_generations(three_generations):
    tree = services.descendants(three_generations["Gp1"], generations=1)

    assert generations(tree) == {"Gp1": (0,), "Père": (1,)}


@pytest.fixture
def cousins_marriage():
    """Deux cousins germains se marient : leur enfant a un implexe.

    Aïeul & Aïeule → Frère, Sœur ; Frère & X → Cousin ; Sœur & Y → Cousine ;
    Cousin & Cousine → Enfant.
    """
    p = {n: person(n) for n in ("Aïeul", "Aïeule", "Frère", "Sœur", "X", "Y")}
    p |= {n: person(n) for n in ("Cousin", "Cousine", "Enfant")}
    union(p["Aïeul"], p["Aïeule"], p["Frère"], p["Sœur"])
    union(p["Frère"], p["X"], p["Cousin"])
    union(p["Sœur"], p["Y"], p["Cousine"])
    union(p["Cousin"], p["Cousine"], p["Enfant"])
    return p


def test_ancestors_with_implex_keep_each_person_once(cousins_marriage):
    tree = services.ancestors(cousins_marriage["Enfant"])

    assert len(tree.nodes) == 9
    aieul = tree.nodes[cousins_marriage["Aïeul"].pk]
    assert aieul.generations == (3,)
    assert aieul.paths == 2
    assert aieul.is_implex
    assert not tree.nodes[cousins_marriage["Frère"].pk].is_implex
    # La filiation des grands-parents vers les arrière-grands-parents n'est pas doublée.
    assert len(tree.filiations) == len({f.pk for f in tree.filiations}) == 5
    assert len(tree.unions) == 4


def test_implex_across_generations():
    """Un oncle épouse sa nièce : l'aïeul apparaît aux générations 2 et 3."""
    aieul, aieule, oncle, soeur, x, niece, enfant = (
        person(n) for n in ("Aïeul", "Aïeule", "Oncle", "Sœur", "X", "Nièce", "Enfant")
    )
    union(aieul, aieule, oncle, soeur)
    union(soeur, x, niece)
    union(oncle, niece, enfant)

    tree = services.ancestors(enfant)

    assert tree.nodes[aieul.pk].generations == (2, 3)
    assert tree.nodes[aieul.pk].paths == 2
    assert aieul in tree.by_generation()[2]
    assert aieul in tree.by_generation()[3]

    down = services.descendants(aieul)
    assert down.nodes[enfant.pk].generations == (2, 3)
    assert down.nodes[niece.pk].generations == (2,)


def test_descendants_with_implex(cousins_marriage):
    tree = services.descendants(cousins_marriage["Aïeul"])

    enfant = tree.nodes[cousins_marriage["Enfant"].pk]
    assert enfant.generations == (3,)
    assert enfant.paths == 2
    assert names(tree.by_generation()[3]) == {"Enfant"}
    assert len(tree.filiations) == 5


def test_accidental_cycle_does_not_loop():
    """Données incohérentes : A est parent de B, B parent de C, C parent de A."""
    a, b, c = person("A"), person("B"), person("C")
    union(a, None, b)
    union(b, None, c)
    union(c, None, a)

    up = services.ancestors(a)
    assert generations(up) == {"A": (0,), "C": (1,), "B": (2,)}
    assert len(up.filiations) == 2

    down = services.descendants(a)
    assert generations(down) == {"A": (0,), "B": (1,), "C": (2,)}
    assert len(down.filiations) == 2


def test_child_partner_of_own_union_does_not_loop():
    """Données incohérentes enregistrées sans validation : un enfant partenaire de son union."""
    a, b = person("A"), person("B")
    u = Union.objects.create(partner1=a, partner2=b)
    Filiation.objects.create(child=a, union=u)

    tree = services.ancestors(a)

    assert generations(tree) == {"A": (0,)}
    assert tree.filiations == []


# Nombre de requêtes


def build_pedigree(depth: int) -> Person:
    """Arbre d'ascendance complet sur ``depth`` générations ; renvoie la personne centrale."""
    root = person("Racine")
    current = [root]
    for _ in range(depth):
        next_generation = []
        for child in current:
            father, mother = person("Père"), person("Mère")
            union(father, mother, child)
            next_generation += [father, mother]
        current = next_generation
    return root


def build_descendance(depth: int, children_per_couple: int = 3) -> Person:
    root = person("Racine")
    current = [root]
    for _ in range(depth):
        next_generation = []
        for parent in current:
            kids = [person("Enfant") for _ in range(children_per_couple)]
            union(parent, person("Conjoint"), *kids)
            next_generation += kids
        current = next_generation
    return root


def test_simple_queries_use_one_query_each(django_assert_num_queries, three_generations):
    pere = three_generations["Père"]
    with django_assert_num_queries(1):
        services.parents(pere)
    with django_assert_num_queries(1):
        services.children(pere)
    with django_assert_num_queries(1):
        services.partners(pere)
    with django_assert_num_queries(2):
        services.siblings(three_generations["Paul"])


def test_ancestors_queries_are_bounded_by_generation(django_assert_max_num_queries):
    root = build_pedigree(5)  # 63 personnes

    with django_assert_max_num_queries(6):  # 5 générations + 1 pour constater la fin
        tree = services.ancestors(root)
    assert len(tree.nodes) == 63
    # Accéder aux liens ne déclenche pas de requête.
    with django_assert_max_num_queries(0):
        for f in tree.filiations:
            _ = (f.child.given_names, f.union.partner1, f.union.partner2)

    with django_assert_max_num_queries(3):
        services.ancestors(root, generations=3)


def test_descendants_queries_are_bounded_by_generation(django_assert_max_num_queries):
    root = build_descendance(4)  # 1 + 3 + 9 + 27 + 81 descendants

    with django_assert_max_num_queries(2 * 5):
        tree = services.descendants(root)
    assert len(tree.nodes) == 121
    with django_assert_max_num_queries(0):
        for f in tree.filiations:
            _ = (f.child.given_names, f.union.partner1, f.union.partner2)

    with django_assert_max_num_queries(2 * 2):
        services.descendants(root, generations=2)


def test_unions_of_several_people_in_one_query(django_assert_num_queries, three_generations):
    p = three_generations

    with django_assert_num_queries(1):
        unions = services.unions_of([p["Père"], p["Gp1"]])
        partners = {(str(u.partner1), str(u.partner2)) for u in unions}

    assert partners == {("Gp1", "Gm1"), ("Père", "Mère"), ("Père", "Belle-mère")}
    with django_assert_num_queries(0):
        assert services.unions_of([]) == []


def test_load_main_events_on_loaded_objects(django_assert_num_queries, three_generations):
    pere = three_generations["Père"]
    Event.objects.create(kind=Event.Kind.BIRTH, person=pere, date="1900")
    tree = services.descendants(pere, 1)

    with django_assert_num_queries(2):
        services.load_main_events([n.person for n in tree.nodes.values()], tree.unions.values())
    with django_assert_num_queries(0):
        births = {str(n.person): n.person.birth for n in tree.nodes.values()}
        marriages = [u.marriage for u in tree.unions.values()]

    assert str(births["Père"].date) == "1900"
    assert births["Tom"] is None
    assert marriages == [None, None]
    with django_assert_num_queries(0):
        services.load_main_events()


# Arbre centré


def test_centered_tree_gathers_lineage_and_partners(three_generations):
    p = three_generations
    Union.objects.create(partner1=p["Paul"], partner2=person("Conjointe"))

    tree = services.centered_tree(p["Père"], 1, 1)

    assert names(tree.people.values()) == {
        "Gp1",
        "Gm1",
        "Père",
        "Mère",
        "Belle-mère",
        "Paul",
        "Léa",
        "Tom",
        "Conjointe",
    }
    assert names(tree.people[pk] for pk in tree.partners) == {"Mère", "Belle-mère", "Conjointe"}
    # Unions : celle des grands-parents, les deux du père, celle de Paul (dernière génération).
    assert len(tree.unions) == 4
    assert len(tree.filiations) == 4  # Père, Paul, Léa, Tom
    assert tree.ancestors.nodes[p["Père"].pk].generations == (0,)


@pytest.mark.parametrize("width", [1, 3])
def test_centered_tree_queries_are_bounded_by_generation(django_assert_max_num_queries, width):
    root = build_descendance(3, children_per_couple=width)
    current = [root]
    for _ in range(3):  # ascendance complète sur trois générations
        parents = []
        for child in current:
            father, mother = person("Père"), person("Mère")
            union(father, mother, child)
            parents += [father, mother]
        current = parents

    # 3 générations d'ascendants (1 chacune), 3 de descendants (2 chacune), puis les unions
    # de la lignée et les événements des personnes et des unions.
    with django_assert_max_num_queries(3 + 2 * 3 + 3):
        tree = services.centered_tree(root, 3, 3)
    with django_assert_max_num_queries(0):
        for p in tree.people.values():
            _ = (p.birth, p.death, p.baptism, p.burial)
        for u in tree.unions.values():
            _ = u.marriage
    assert len(tree.ancestors.nodes) == 15
    assert len(tree.descendants.nodes) == 1 + width + width**2 + width**3


@pytest.mark.parametrize("depth", [1, 4])
def test_known_generations_reads_one_level_per_query(django_assert_num_queries, depth):
    root = build_descendance(depth)
    leaf = list(services.descendants(root).nodes.values())[-1].person

    # Une requête par génération, plus une par côté pour constater la fin.
    with django_assert_num_queries(depth + 2):
        assert services.known_generations(root) == (0, depth)
    assert services.known_generations(leaf)[0] == depth


def test_known_generations_follow_the_longest_path_of_an_implex():
    aieul, enfant, petit_enfant = person("Aïeul"), person("Enfant"), person("Petit-enfant")
    union(aieul, None, enfant)
    # Enfant et petit-enfant de l'aïeul : deux chemins, de longueurs 2 et 3 jusqu'à Fin.
    union(enfant, None, petit_enfant)
    fin = person("Fin")
    union(aieul, petit_enfant, fin)

    assert services.known_generations(fin) == (3, 0)
    assert services.known_generations(aieul) == (0, 3)


def test_known_generations_ignore_a_cycle():
    a, b, c = person("A"), person("B"), person("C")
    union(a, None, b)
    union(b, None, c)
    union(c, None, a)  # incohérent : A serait son propre ascendant

    assert services.known_generations(a) == (2, 2)
    assert services.ancestors(a).nodes[b.pk].generations == (2,)
