"""La vue d'ensemble : la même sur tous les affichages, pour zoomer et se déplacer.

Sa géométrie se teste sans navigateur, dans ``tests/js/minimap.test.mjs``.
"""

import itertools

import pytest
from playwright.sync_api import expect

from .test_displays import GRAPHS, MAPS, SIZES, SYMBOL, boxes, graphs, overlap, person

PAGES = [pytest.param(path, id=name) for name, path in {**GRAPHS, **MAPS}.items()]


def view(page):
    """Ce qui change quand la vue bouge : la transformation du dessin ou de la carte."""
    return page.evaluate(
        "() => [...document.querySelectorAll('[data-role=graph] > svg > g,"
        " .leaflet-map-pane, .leaflet-proxy')].map((e) =>"
        " (e.getAttribute('transform') ?? '') + e.style.transform).join('|')"
    )


def moved(page, before):
    page.wait_for_function(
        "(before) => [...document.querySelectorAll('[data-role=graph] > svg > g,"
        " .leaflet-map-pane, .leaflet-proxy')].map((e) =>"
        " (e.getAttribute('transform') ?? '') + e.style.transform).join('|') !== before",
        arg=before,
    )


def frame(page):
    return page.locator("[data-minimap=frame]").bounding_box()


@pytest.mark.parametrize("path", PAGES)
def test_zoom_move_and_show_all(open_page, path):
    page = open_page(path)
    minimap = page.locator("[data-role=minimap]")
    expect(minimap).to_be_visible()
    overview = page.locator("[data-minimap=overview]")
    expect(overview).to_be_visible()

    before = view(page)
    for _ in range(3):
        page.locator("[data-minimap=zoom-in]").click()
        page.wait_for_timeout(350)
    moved(page, before)
    zoomed = frame(page)
    assert zoomed["height"] < overview.bounding_box()["height"] - 20

    # Un clic dans la vue d'ensemble déplace la vue, et le cadre avec elle.
    area = overview.bounding_box()
    before = view(page)
    page.mouse.click(area["x"] + 20, area["y"] + 20)
    moved(page, before)
    page.wait_for_timeout(100)
    assert frame(page) != zoomed

    # Au clavier : les flèches.
    before = view(page)
    overview.focus()
    page.keyboard.press("ArrowRight")
    moved(page, before)

    before = view(page)
    page.locator("[data-minimap=fit]").click()
    moved(page, before)


@pytest.mark.parametrize("path", PAGES)
def test_dragging_the_overview_moves_the_view(open_page, path):
    page = open_page(path)
    for _ in range(3):
        page.locator("[data-minimap=zoom-in]").click()
        page.wait_for_timeout(350)
    area = page.locator("[data-minimap=overview]").bounding_box()
    page.mouse.move(area["x"] + area["width"] / 2, area["y"] + area["height"] / 2)
    page.mouse.down()
    before = view(page)
    page.mouse.move(area["x"] + 10, area["y"] + 10, steps=5)
    page.mouse.up()
    moved(page, before)


def assert_apart_and_inside(page, size):
    """Ni la boîte du haut, ni le bloc du bas, ni le panneau, ni l'attribution ne se recouvrent."""
    parts = boxes(page, "[data-role=controls]:visible, [data-minimap-dock]")
    panel = boxes(page, "[data-role=panel]:visible")
    attribution = boxes(page, ".leaflet-control-attribution")
    blocks = [*parts, *panel, *attribution]
    for first, second in itertools.combinations(blocks, 2):
        # La feuille du panneau, sur téléphone, passe sur l'attribution de la carte.
        if size[0] < 640 and first in panel and second in attribution:
            continue
        assert not overlap(first, second), (first, second)
    for box in blocks:
        assert 0 <= box["x"] <= size[0] - box["width"] + 1
        assert 0 <= box["y"] <= size[1] - box["height"] + 1


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", PAGES)
def test_blocks_do_not_overlap(open_page, path, size):
    page = open_page(path, size)
    expect(page.locator("[data-role=minimap]")).to_be_visible()
    # Sur téléphone, la vue d'ensemble est repliée : les boutons seuls.
    expect(page.locator("[data-minimap=overview]")).to_be_visible(visible=size[0] >= 640)
    page.wait_for_timeout(100)
    assert_apart_and_inside(page, size)

    if path in GRAPHS.values():
        person(page, "Paul").focus()
    else:
        page.locator(".leaflet-marker-icon[role=button]").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator("[data-role=panel]")).to_be_visible()
    page.wait_for_timeout(100)
    assert_apart_and_inside(page, size)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", PAGES)
def test_legend_and_help_bubbles_stay_in_the_window(open_page, path, size):
    page = open_page(path, size)
    if size[0] < 640:
        page.locator("[data-role=toggle]").click()
    box = page.locator("[data-role=box]")
    legend = box.get_by_role("button", name="Légende", exact=True)
    # Les cartes n'ont pas de légende : ni bouton.
    expect(legend).to_have_count(1 if path in GRAPHS.values() else 0)
    for button in [*legend.all(), box.locator("[data-role=help] button")]:
        bubble = page.locator(f"#{button.get_attribute('aria-describedby')}")
        expect(bubble).to_be_hidden()
        button.focus()
        expect(bubble).to_be_visible()
        rect = bubble.bounding_box()
        assert 0 <= rect["x"] <= size[0] - rect["width"]
        assert 0 <= rect["y"] <= size[1] - rect["height"] + 1
        button.blur()
        page.mouse.move(size[0] - 1, size[1] - 1)
        button.hover()
        expect(bubble).to_be_visible()
        page.mouse.move(size[0] - 1, size[1] - 1)


def assert_frame_whole(page):
    """Le cadre est dans la vignette, sans que ses coins arrondis ou les siens le coupent."""
    overview = page.locator("[data-minimap=overview]")
    area, box = overview.bounding_box(), frame(page)
    radius = "(element) => parseFloat(getComputedStyle(element).borderTopLeftRadius)"
    outer, inner = overview.evaluate(radius), page.locator("[data-minimap=frame]").evaluate(radius)
    gaps = [
        box["x"] - area["x"],
        box["y"] - area["y"],
        area["x"] + area["width"] - box["x"] - box["width"],
        area["y"] + area["height"] - box["y"] - box["height"],
    ]
    assert min(gaps) >= 1
    # Un coin d'un rayon au moins égal à celui de la vignette moins la marge reste dedans.
    assert inner >= outer - min(gaps)


@pytest.mark.parametrize("path", PAGES)
def test_frame_keeps_its_corners_at_every_scale(open_page, path):
    page = open_page(path)
    for action in ["zoom-out"] * 4 + ["zoom-in"] * 7:
        page.locator(f"[data-minimap={action}]").click()
        page.wait_for_timeout(300)
        assert_frame_whole(page)
    # Loin du dessin.
    page.locator("[data-minimap=overview]").focus()
    for _ in range(30):
        page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    assert_frame_whole(page)


def test_overview_folds_and_unfolds(open_page):
    page = open_page(GRAPHS["arbre"])
    overview = page.locator("[data-minimap=overview]")
    toggle = page.locator("[data-minimap=toggle]")
    toggle.click()
    expect(overview).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(overview).to_be_visible()


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", graphs())
def test_nobody_left_under_a_block_after_show_all(open_page, path, size):
    page = open_page(path, size)
    page.locator("[data-minimap=fit]").click()
    page.wait_for_timeout(100)
    blocks = boxes(page, "[data-minimap-dock]")
    if path == GRAPHS["frise"]:
        blocks += boxes(page, "[data-role=controls]")
    for item in page.locator("[data-role=graph] [role=button]").all():
        symbol = item.locator(SYMBOL).first.bounding_box()
        for block in blocks:
            assert not overlap(block, symbol)


def test_timeline_opens_with_the_central_person_clear(open_page):
    page = open_page(GRAPHS["frise"], (1280, 590))
    bar = person(page, "Paul").locator(SYMBOL).first.bounding_box()
    for block in boxes(page, "[data-role=controls], [data-minimap-dock]"):
        assert not overlap(block, bar)


def block_of(page, selector="[data-minimap-dock]"):
    return page.locator(selector).first.bounding_box()


# Ce que chaque dessin montre d'une personne, quand on la touche.
TOUCHED = {
    "arbre": ":scope > rect[stroke-width]",
    "reseau": ":scope > path",
    "eventail": ":scope > path",
    "frise": "[data-shapes] > rect >> nth=1",
}


@pytest.mark.parametrize("size", [(390, 844), (375, 600)], ids=["telephone", "petit"])
@pytest.mark.parametrize("name", TOUCHED)
def test_touched_person_does_not_end_under_the_block(open_page, name, size):
    page = open_page(GRAPHS[name], size)
    people = page.locator("[data-role=graph] [role=button]")
    tried = 0
    for index in range(people.count()):
        shape = people.nth(index).locator(TOUCHED[name]).first
        box = shape.bounding_box()
        if not box:
            continue
        x, y = box["x"] + box["width"] / 2, box["y"] + min(box["height"] / 2, 20)
        # Seulement ce qu'un doigt peut toucher.
        if not page.evaluate(
            "([x, y]) => !!document.elementFromPoint(x, y)"
            "?.closest('[data-role=graph] [role=button]')",
            [x, y],
        ):
            continue
        page.mouse.click(x, y)
        page.wait_for_timeout(700)
        selected = page.locator("[data-role=graph] [role=button][aria-pressed=true]").first
        box = selected.locator(TOUCHED[name]).first.bounding_box()
        block = block_of(page)
        under = block["x"] < box["x"] + box["width"] and box["x"] < block["x"] + block["width"]
        if name == "frise":
            # Le haut de la barre, où est le nom, reste lisible au-dessus du bloc.
            seen = min(block["y"], box["y"] + box["height"]) - max(box["y"], 64)
            covered = under and box["y"] + box["height"] > block["y"] and seen < 40
        else:
            centre = box["y"] + box["height"] / 2
            middle = box["x"] + box["width"] / 2
            covered = (
                block["x"] < middle < block["x"] + block["width"]
                and block["y"] < centre < block["y"] + block["height"]
            )
        assert not covered, (index, box, block)
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        tried += 1
        if tried == 6:
            break
    assert tried


def box_content_bottom(page):
    """Le bas de ce que la boîte des réglages montre (ce qui défile hors d'elle ne compte pas)."""
    return page.locator("[data-role=box]").evaluate(
        "(box) => Math.max(...[...box.querySelectorAll('*')]"
        ".filter((e) => e.getClientRects().length"
        " && !e.closest('[data-role=search-results], .help-bubble')).map((e) => {"
        " const clip = e.closest('[data-role=box-rest]')?.getBoundingClientRect().bottom;"
        " return Math.min(e.getBoundingClientRect().bottom, clip ?? Infinity); }))"
    )


@pytest.mark.parametrize(
    ("size", "panel"),
    [((1280, 660), False), ((390, 844), True), ((375, 600), False)],
    ids=["portable", "telephone-panneau", "petit"],
)
@pytest.mark.parametrize("path", PAGES)
def test_settings_box_stays_above_the_block_and_the_panel(open_page, path, size, panel):
    page = open_page(path, size)
    if panel:
        if path in GRAPHS.values():
            person(page, "Paul").focus()
        else:
            page.locator(".leaflet-marker-icon[role=button]").first.focus()
        page.keyboard.press("Enter")
        expect(page.locator("[data-role=panel]")).to_be_visible()
    if size[0] < 640:
        page.locator("[data-role=toggle]").click()
    page.wait_for_timeout(200)
    bottom = box_content_bottom(page)
    assert bottom <= block_of(page)["y"] + 1
    if panel:
        assert bottom <= block_of(page, "[data-role=panel]")["y"] + 1


@pytest.mark.parametrize("size", [(375, 600), (1366, 630)], ids=["petit", "bas"])
@pytest.mark.parametrize("path", PAGES)
def test_search_results_are_not_clipped(open_page, path, size):
    page = open_page(path, size)
    if size[0] < 640:
        page.locator("[data-role=toggle]").click()
    # La recherche revient une fois la personne retirée.
    remove = page.get_by_role("button", name="Retirer la personne choisie")
    if remove.is_visible():
        remove.click()
    page.locator("[data-role=search-input]").fill("Kerivel")
    page.keyboard.press("Enter")
    results = page.locator("[data-role=search-results] li")
    expect(results.first).to_be_visible()
    for item in results.all()[:4]:
        box = item.bounding_box()
        assert page.evaluate(
            "([x, y]) => !!document.elementFromPoint(x, y)?.closest('[data-role=search-results]')",
            [box["x"] + 20, box["y"] + box["height"] / 2],
        )


def test_overview_is_redrawn_when_the_window_changes(open_page):
    page = open_page(GRAPHS["arbre"])
    sizes = (
        "() => { const c = document.querySelector('[data-minimap=overview] canvas');"
        " return [c.width - c.clientWidth * devicePixelRatio,"
        " c.height - c.clientHeight * devicePixelRatio]; }"
    )
    for size in [(700, 900), (1440, 600), (1440, 900)]:
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.wait_for_timeout(300)
        assert page.evaluate(sizes) == [0, 0]
        assert_frame_whole(page)


@pytest.mark.parametrize("height", [420, 500, 580])
@pytest.mark.parametrize("path", ["/carte/", "/carte/migrations/"], ids=["carte", "migrations"])
def test_small_map_with_panel_keeps_a_reasonable_zoom(open_page, path, height):
    """Marges plus hautes que la carte : les lieux (Brest, Paris, Lyon) restent cadrés."""
    page = open_page(path, (375, height))
    page.locator(".leaflet-marker-icon[role=button]").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator("[data-role=panel]")).to_be_visible()
    # Le bouton peut être sous la feuille sur une fenêtre aussi basse.
    page.locator("[data-minimap=fit]").dispatch_event("click")
    page.wait_for_timeout(600)
    zooms = page.evaluate(
        "() => [...document.querySelectorAll('.leaflet-tile-container img')]"
        ".map((tile) => Number(tile.src.split('/').at(-3)))"
    )
    assert zooms
    assert all(3 <= zoom <= 6 for zoom in zooms), zooms


@pytest.mark.parametrize("size", [(300, 340), (260, 340)], ids=["300", "260"])
def test_show_all_is_not_shrunk_to_nothing_by_the_block(open_page, size):
    page = open_page(GRAPHS["arbre"], size)
    toggle = page.locator("[data-minimap=toggle]")

    def scale():
        page.locator("[data-minimap=fit]").dispatch_event("click")
        page.wait_for_timeout(200)
        transform = page.locator("[data-role=graph] > svg > g").get_attribute("transform")
        return float(transform.split("scale(")[1].rstrip(")"))

    folded = scale()
    toggle.dispatch_event("click")
    assert scale() >= folded / 3


def test_overview_holds_the_curved_journeys(open_page):
    """Les trajets courbes débordent de leurs deux lieux : la vignette les contient."""
    page = open_page("/carte/migrations/")
    painted = page.locator("[data-minimap=overview] canvas").evaluate(
        "(c) => { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;"
        " let n = 0; for (let y = 0; y < c.height; y += 1) for (let x = 0; x < c.width; x += 1)"
        " if (d[4 * (y * c.width + x) + 3] && (x < 2 || y < 2 || x >= c.width - 2"
        " || y >= c.height - 2)) n += 1; return n; }"
    )
    assert painted == 0
