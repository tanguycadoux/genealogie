"""La vue d'ensemble : la même sur tous les affichages, pour zoomer et se déplacer.

Sa géométrie se teste sans navigateur, dans ``tests/js/minimap.test.mjs``.
"""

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


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", PAGES)
def test_minimap_covers_neither_panel_legend_nor_attribution(open_page, path, size):
    page = open_page(path, size)
    minimap = page.locator("[data-role=minimap]")
    expect(minimap).to_be_visible()
    # Sur téléphone, la vue d'ensemble est repliée : les boutons seuls.
    expect(page.locator("[data-minimap=overview]")).to_be_visible(visible=size[0] >= 640)

    if path in GRAPHS.values():
        person(page, "Paul").focus()
        page.keyboard.press("Enter")
    else:
        page.locator(".leaflet-marker-icon[role=button]").first.focus()
        page.keyboard.press("Enter")
    expect(page.locator("[data-role=panel]")).to_be_visible()
    page.wait_for_timeout(100)
    box = minimap.bounding_box()
    for other in boxes(page, "[data-minimap-avoid]:visible, .leaflet-control-attribution"):
        assert not overlap(box, other)
    assert 0 <= box["x"] <= size[0] - box["width"]
    assert 0 <= box["y"] <= size[1] - box["height"]


def test_overview_folds_and_unfolds(open_page):
    page = open_page(GRAPHS["arbre"])
    overview = page.locator("[data-minimap=overview]")
    toggle = page.locator("[data-minimap=toggle]")
    toggle.click()
    expect(overview).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(overview).to_be_visible()


@pytest.mark.parametrize("path", graphs())
def test_nobody_left_under_the_minimap_after_show_all(open_page, path):
    page = open_page(path)
    page.locator("[data-minimap=fit]").click()
    page.wait_for_timeout(100)
    box = page.locator("[data-role=minimap]").bounding_box()
    for item in page.locator("[data-role=graph] [role=button]").all():
        assert not overlap(box, item.locator(SYMBOL).first.bounding_box())
