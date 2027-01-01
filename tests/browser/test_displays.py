"""Chaque affichage s'ouvre sans erreur, tient dans la fenêtre et répond aux gestes communs.

Les calculs (positions, chemins, années) se testent sans navigateur, dans ``tests/js/``.
"""

import re

import pytest
from playwright.sync_api import expect

SIZES = [
    pytest.param((1280, 590), id="portable"),
    pytest.param((1440, 900), id="bureau"),
    pytest.param((390, 844), id="telephone"),
]
GRAPHS = {
    "reseau": "/reseau/1/",
    "arbre": "/arbre/1/",
    "eventail": "/arbre/1/?vue=eventail",
    "frise": "/frise/1/",
}
MAPS = {
    "carte": "/carte/",
    "carte-lignee": "/carte/1/",
    "migrations": "/carte/migrations/",
}


def graphs():
    return [pytest.param(path, id=name) for name, path in GRAPHS.items()]


def pages_and_sizes():
    """Chaque page à chaque taille."""
    for name, path in {**GRAPHS, **MAPS}.items():
        for size in SIZES:
            yield pytest.param(path, *size.values, id=f"{name}-{size.id}")


def scrolls(page) -> bool:
    return page.evaluate(
        "() => { const { scrollHeight, scrollWidth, clientHeight, clientWidth } ="
        " document.scrollingElement;"
        " return scrollHeight > clientHeight || scrollWidth > clientWidth; }"
    )


def show_all(page):
    """« Tout voir », le bouton de la vue d'ensemble."""
    page.locator("[data-minimap=fit]").click()


def person(page, name):
    """La personne dans le dessin."""
    return page.locator("[data-role=graph] [role=button]").and_(
        page.get_by_role("button", name=re.compile(rf"^{name} Kerivel", re.IGNORECASE))
    )


# Ce qui représente une personne, hors de son nom (qui ne répond pas au clic) : sa barre sur
# la frise, sinon son symbole ou son secteur.
SYMBOL = "[data-shapes] > rect, :scope > path"


def symbol(page, name):
    return person(page, name).locator(SYMBOL).first


@pytest.mark.parametrize(("path", "size"), list(pages_and_sizes()))
def test_page_fits_in_the_window(open_page, path, size):
    page = open_page(path, size)
    expect(page.locator("[data-role=graph], [data-role=map]").first).to_be_visible()
    assert not scrolls(page)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", graphs())
def test_whole_drawing_is_visible(open_page, path, size):
    page = open_page(path, size)
    show_all(page)
    page.wait_for_timeout(100)
    area = page.locator("[data-role=graph] > svg").bounding_box()
    people = page.locator("[data-role=graph] [role=button]")
    assert people.count() >= 14
    for item in people.all():
        box = item.locator(SYMBOL).first.bounding_box()
        assert area["x"] - 1 <= box["x"]
        assert box["x"] + box["width"] <= area["x"] + area["width"] + 1
        assert area["y"] - 1 <= box["y"]
        assert box["y"] + box["height"] <= area["y"] + area["height"] + 1


@pytest.mark.parametrize("path", graphs())
def test_selecting_a_person_then_going_back(open_page, path):
    page = open_page(path)
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_hidden()

    symbol(page, "Père de Paul").click()
    expect(panel).to_be_visible()
    expect(panel.locator("[data-role=panel-name]")).to_contain_text("Père de Paul")
    assert "selection=" in page.url

    page.go_back()
    expect(panel).to_be_hidden()
    assert "selection=" not in page.url

    page.go_forward()
    expect(panel).to_be_visible()


@pytest.mark.parametrize("path", graphs())
def test_keyboard_opens_and_closes_the_panel(open_page, path):
    page = open_page(path)
    panel = page.locator("[data-role=panel]")

    person(page, "Père de Paul").focus()
    expect(page.locator("[data-role=tooltip]")).to_contain_text("Naissance : 1870")
    page.keyboard.press("Enter")
    expect(panel).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()


@pytest.mark.parametrize("path", graphs())
def test_double_click_centers_on_the_person(open_page, path):
    page = open_page(path)
    symbol(page, "Père de Paul").dblclick()
    expect(page.locator("[data-role=title]")).to_contain_text("Père de Paul")
    assert not re.search(r"/1/", page.url)


@pytest.mark.parametrize("path", graphs())
def test_two_ctrl_clicks_tell_the_kinship(open_page, path):
    page = open_page(path)
    show_all(page)
    symbol(page, "Père de Paul a").click(modifiers=["Control"])
    symbol(page, "Paul").click(modifiers=["Control"])
    expect(page.locator("[data-role=kinship-sentence]")).to_contain_text(
        "Père de Paul a KERIVEL est le grand-père de Paul KERIVEL"
    )
    # Le reste du dessin est atténué.
    expect(person(page, "Mère de Paul b")).to_have_css("opacity", "0.15")
    expect(person(page, "Paul")).to_have_css("opacity", "1")

    page.keyboard.press("Escape")
    expect(person(page, "Mère de Paul b")).to_have_css("opacity", "1")


def boxes(page, selector):
    return [item.bounding_box() for item in page.locator(selector).all()]


def overlap(first, second) -> bool:
    return (
        first["x"] < second["x"] + second["width"]
        and second["x"] < first["x"] + first["width"]
        and first["y"] < second["y"] + second["height"]
        and second["y"] < first["y"] + first["height"]
    )


@pytest.mark.parametrize("size", SIZES)
def test_timeline_fills_the_window_and_the_box_hides_nobody(open_page, size):
    page = open_page(GRAPHS["frise"], size)
    graph = page.locator("[data-role=graph]").bounding_box()
    assert graph["width"] == size[0]
    assert graph["y"] + graph["height"] == size[1]

    show_all(page)
    page.wait_for_timeout(100)
    # Sur téléphone, la boîte est repliée en un bouton.
    selector = "[data-role=toggle]" if size[0] < 640 else "[data-role=box]"
    blocks = boxes(page, f"{selector}, [data-minimap-dock]")
    assert len(blocks) == 2
    for bar in boxes(page, "[data-role=graph] [role=button] [data-shapes] > rect:first-child"):
        for block in blocks:
            assert not overlap(bar, block)


def test_timeline_shows_all_beside_the_panel(open_page):
    page = open_page(GRAPHS["frise"])
    symbol(page, "Père de Paul").click()
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_visible()
    show_all(page)
    page.wait_for_timeout(100)
    left = panel.bounding_box()["x"]
    for bar in boxes(page, "[data-role=graph] [role=button] [data-shapes] > rect:first-child"):
        assert bar["x"] + bar["width"] <= left


@pytest.mark.parametrize("zoomed", [False, True], ids=["intact", "zoome"])
@pytest.mark.parametrize("path", [GRAPHS["arbre"], GRAPHS["eventail"]], ids=["arbre", "eventail"])
def test_panel_does_not_hide_the_selected_person(open_page, path, zoomed):
    """Le panneau est posé sur le dessin, recadré à côté, ou déplacé s'il a déjà été réglé."""
    page = open_page(path, (1280, 590))
    if zoomed:
        show_all(page)
        area = page.locator("[data-role=graph]").bounding_box()
        page.mouse.move(area["x"] + area["width"] / 2, area["y"] + area["height"] / 2)
        page.mouse.down()
        page.mouse.move(area["x"] + area["width"] / 2 + 250, area["y"] + area["height"] / 2)
        page.mouse.up()
    # La personne la plus à droite : la première que le panneau couvrirait.
    people = page.locator("[data-role=graph] [role=button]")
    rightmost = max(people.all(), key=lambda item: item.locator(SYMBOL).first.bounding_box()["x"])
    rightmost.focus()
    page.keyboard.press("Enter")
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_visible()
    page.wait_for_timeout(100)

    box = rightmost.locator(SYMBOL).first.bounding_box()
    assert box["x"] + box["width"] / 2 < panel.bounding_box()["x"]


def test_map_marker_lists_the_events_of_the_place(open_page):
    page = open_page("/carte/")
    marker = page.locator(".leaflet-marker-icon").first
    marker.focus()
    page.keyboard.press("Enter")
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_visible()
    expect(panel.locator("[data-role=panel-events]")).to_contain_text("KERIVEL")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()


# Toutes les générations par défaut (#163) : le curseur s'arrête à ce qui est connu (3
# générations au-dessus de Paul, 3 au-dessous), et son dernier cran vaut « tout ».


def loaded(page):
    """Attend la fin du chargement en cours (le point de montage est « occupé » pendant)."""
    expect(page.locator("[aria-busy=true]")).to_have_count(0)


DEPTH_SLIDERS = [
    pytest.param("/arbre/1/", "ancestors", "ascendants", "3", "tous", id="arbre"),
    pytest.param("/frise/1/", "ancestors", "ascendants", "3", "tous", id="frise"),
    pytest.param("/carte/1/", "generations", "generations", "3", "toutes", id="carte"),
    pytest.param("/carte/migrations/1/", "generations", "generations", "3", "toutes", id="migr"),
    pytest.param("/reseau/1/", "degrees", "degres", None, "tous", id="reseau"),
]


@pytest.mark.parametrize(("path", "role", "parameter", "known", "everything"), DEPTH_SLIDERS)
def test_depth_slider_goes_down_and_back_up_to_everything(
    open_page, path, role, parameter, known, everything
):
    page = open_page(path)
    loaded(page)
    slider = page.locator(f"[data-role={role}]")
    label = page.locator(f"[data-role={role}-value]")
    expect(label).to_have_text(everything)
    top = slider.get_attribute("max")
    assert top == known or (known is None and 3 <= int(top) < 20)
    assert slider.input_value() == top

    slider.fill("1")
    loaded(page)
    assert f"{parameter}=1" in page.url
    expect(label).to_have_text("1")
    assert slider.get_attribute("max") == top

    slider.fill(top)
    loaded(page)
    assert f"{parameter}=" not in page.url
    expect(label).to_have_text(everything)


# La carte principale (#123) : le nom de la personne et sa croix, la recherche sans personne,
# le décompte, la légende et l'aide.


@pytest.mark.parametrize("path", [pytest.param(p, id=n) for n, p in {**GRAPHS, **MAPS}.items()])
def test_search_comes_back_once_the_person_is_removed(open_page, path):
    page = open_page(path)
    loaded(page)
    box = page.locator("[data-role=box]")
    title = box.locator("[data-role=title]")
    search = box.get_by_role("searchbox", name="Rechercher une personne")
    remove = box.get_by_role("button", name="Retirer la personne choisie")
    expect(box.locator("[data-role=status]")).not_to_be_empty()
    chosen = "Paul KERIVEL" in title.inner_text()

    if chosen:
        expect(search).to_be_hidden()
        remove.click()
        loaded(page)
    expect(title).not_to_contain_text("Paul")
    expect(search).to_be_visible()
    expect(remove).to_be_hidden()

    search.fill("paul kerivel")
    search.press("Enter")
    box.locator("[data-role=search-results] button").filter(
        has_text=re.compile("^Paul KERIVEL", re.IGNORECASE)
    ).first.click()
    loaded(page)
    expect(title).to_have_text("Paul KERIVEL")
    expect(search).to_be_hidden()
    expect(remove).to_be_focused()


@pytest.mark.parametrize("path", ["/carte/1/", "/carte/migrations/1/"], ids=["carte", "migr"])
def test_dates_follow_the_person_on_the_maps(open_page, path):
    page = open_page(path)
    loaded(page)
    dates = page.locator("[data-role=dates]")
    expect(dates).to_have_text("1900 – 1970")
    page.get_by_role("button", name="Retirer la personne choisie").click()
    loaded(page)
    expect(dates).to_be_empty()
    page.go_back()
    loaded(page)
    expect(dates).to_have_text("1900 – 1970")


def test_escape_closes_a_bubble_before_the_panel(open_page):
    page = open_page("/arbre/1/")
    loaded(page)
    person(page, "Paul").focus()
    page.keyboard.press("Enter")
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_visible()
    page.get_by_role("button", name="Légende").focus()
    bubble = page.locator("#arbre-legende")
    expect(bubble).to_be_visible()
    page.keyboard.press("Escape")
    expect(bubble).to_be_hidden()
    expect(panel).to_be_visible()


@pytest.mark.parametrize("path", graphs())
def test_back_finds_the_removed_person_again(open_page, path):
    page = open_page(path)
    loaded(page)
    title = page.locator("[data-role=title]")
    page.get_by_role("button", name="Retirer la personne choisie").click()
    loaded(page)
    expect(title).not_to_contain_text("Paul")

    page.go_back()
    loaded(page)
    expect(title).to_have_text("Paul KERIVEL")


def test_back_keeps_the_selection_the_kinship_drawing_did_not_have(open_page):
    """Le lien de parenté restauré ne cherche pas la personne sélectionnée sur l'ancien
    dessin, qui ne l'a pas."""
    page = open_page("/reseau/1/")
    loaded(page)
    show_all(page)
    symbol(page, "Père de Paul a").click()
    expect(page.locator("[data-role=panel]")).to_be_visible()
    selected = page.url.split("?")[1]

    page.locator("[data-role=degrees]").fill("1")
    loaded(page)
    show_all(page)
    symbol(page, "Paul").click(modifiers=["Control"])
    symbol(page, "Jeanne").click(modifiers=["Control"])
    expect(page.locator("[data-role=kinship-sentence]")).to_contain_text("Jeanne")

    page.go_back()
    loaded(page)
    assert page.url.endswith(f"/reseau/1/?{selected}")
    expect(page.locator("[data-role=panel-name]")).to_contain_text("Père de Paul a")


@pytest.mark.parametrize("path", graphs())
def test_lying_phone_keeps_the_overview_above_the_panel(open_page, path):
    page = open_page(path, (844, 390))
    loaded(page)
    expect(page.locator("[data-role=box]")).to_be_hidden()
    expect(page.locator("[data-minimap=overview]")).to_be_hidden()

    person(page, "Paul").focus()
    page.keyboard.press("Enter")
    panel = page.locator("[data-role=panel]")
    expect(panel).to_be_visible()
    page.wait_for_timeout(100)
    dock = page.locator("[data-minimap-dock]").bounding_box()
    assert dock["y"] >= page.locator("[data-role=graph]").bounding_box()["y"]
    assert dock["y"] + dock["height"] <= panel.bounding_box()["y"]
