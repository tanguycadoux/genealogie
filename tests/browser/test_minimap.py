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
    dock = page.locator("[data-minimap-dock]")
    legend = dock.get_by_role("button", name="Légende", exact=True)
    # Les cartes n'ont pas de légende : ni bouton.
    expect(legend).to_have_count(1 if path in GRAPHS.values() else 0)
    for button in [*legend.all(), dock.locator("[data-role=help] button")]:
        bubble = page.locator(f"#{button.get_attribute('aria-describedby')}")
        expect(bubble).to_be_hidden()
        button.focus()
        expect(bubble).to_be_visible()
        box = bubble.bounding_box()
        assert 0 <= box["x"] <= size[0] - box["width"]
        assert 0 <= box["y"] <= size[1] - box["height"]
        button.blur()
        page.mouse.move(size[0] - 1, 1)
        button.hover()
        expect(bubble).to_be_visible()
        page.mouse.move(size[0] - 1, 1)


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
