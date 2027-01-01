"""Essais des affichages dans un vrai navigateur, sur une famille fictive.

Lancés à part des autres tests (``pytest tests/browser``), car ils ont besoin de
Playwright et de Chromium (voir le README) et de la feuille de styles compilée.
``CHROMIUM_PATH`` permet d'utiliser un Chromium déjà installé.
"""

import os
from pathlib import Path

import pytest
from django.conf import settings
from playwright.sync_api import sync_playwright

from apps.genealogy.models import Event, Filiation, Person, Place, Union

# L'API synchrone de Playwright garde une boucle asyncio ouverte dans le fil des tests :
# Django refuserait alors tout accès à la base.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

# Un pixel transparent, à la place des tuiles d'OpenStreetMap : rien ne sort de la machine.
TILE = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)

# Le réseau enregistre sa disposition peu après l'affichage, et encore en se fermant : la
# requête tomberait pendant le nettoyage de la base. Cette écriture a ses tests côté API.
NO_POSITIONS_SAVED = """
  const { fetch } = window;
  window.fetch = (url, options) =>
    String(url).includes("/reseau/positions")
      ? Promise.resolve(Response.json({ saved: 0, unknown: [] }))
      : fetch(url, options);
"""


@pytest.fixture(scope="session", autouse=True)
def compiled_styles():
    if not (Path(settings.BASE_DIR) / "static" / "css" / "app.css").is_file():
        pytest.exit("Styles absents : lancer `python scripts/tailwind.py build`.", returncode=1)


@pytest.fixture(scope="session")
def chromium():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        yield browser
        browser.close()


@pytest.fixture
def open_page(chromium, live_server, family):
    """Ouvre une page de l'application et renvoie la page du navigateur.

    Toute erreur JavaScript, ressource introuvable ou message d'erreur de la console fait
    échouer l'essai, à la fin. Animations réduites : les dessins sont à leur place d'emblée.
    """
    errors = []
    contexts = []

    def open_page(path, size=(1440, 900)):
        context = chromium.new_context(
            viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce"
        )
        contexts.append(context)
        context.route(
            "https://tile.openstreetmap.org/**",
            lambda route: route.fulfill(body=TILE, content_type="image/png"),
        )
        context.add_init_script(NO_POSITIONS_SAVED)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(f"{path} : {error}"))
        page.on(
            "console",
            lambda message: (
                errors.append(f"{path} : {message.text} {message.location['url']}")
                if message.type == "error"
                else None
            ),
        )
        page.goto(live_server.url + path)
        page.wait_for_load_state("networkidle")
        return page

    yield open_page
    for context in contexts:
        context.close()
    assert errors == []


PLACES = [("Brest", 48.39, -4.49), ("Paris", 48.86, 2.35), ("Lyon", 45.76, 4.84)]


@pytest.fixture
def family(transactional_db):
    """Trois générations d'ancêtres et deux de descendants autour de Paul (clé 1), avec sa
    sœur Anne (clé 2), des dates et des lieux. Renvoie les personnes par prénom."""
    places = [
        Place.objects.create(
            name=name,
            latitude=latitude,
            longitude=longitude,
            coordinates_source=Place.CoordinatesSource.MANUAL,
        )
        for name, latitude, longitude in PLACES
    ]
    people = {}

    def add(name, sex, year, *, age=None):
        person = Person.objects.create(
            pk=len(people) + 1, given_names=name, surname="Kerivel", sex=sex
        )
        place = places[len(people) % len(places)]
        Event.objects.create(person=person, kind="birth", date=str(year), place=place)
        if age is not None:
            place = places[(len(people) + 1) % len(places)]
            Event.objects.create(person=person, kind="death", date=str(year + age), place=place)
        people[name] = person
        return person

    def marry(first, second, year, *children):
        union = Union.objects.create(partner1=first, partner2=second, kind="marriage")
        Event.objects.create(union=union, kind="marriage", date=str(year), place=places[1])
        for child in children:
            Filiation.objects.create(child=child, union=union, kind="biological")

    paul = add("Paul", "M", 1900, age=70)
    anne = add("Anne", "F", 1904, age=80)

    def ancestors(child_or_children, year, depth, name):
        """Un couple de parents, et leurs propres parents, sur ``depth`` générations."""
        father = add(f"Père {name}", "M", year, age=65)
        mother = add(f"Mère {name}", "F", year + 2, age=75)
        marry(father, mother, year + 25, *child_or_children)
        if depth > 1:
            ancestors([father], year - 30, depth - 1, f"{name} a")
            ancestors([mother], year - 28, depth - 1, f"{name} b")

    ancestors([paul, anne], 1870, 3, "de Paul")
    jeanne = add("Jeanne", "F", 1902)
    luc, rose = add("Luc", "M", 1926), add("Rose", "F", 1929)
    marry(paul, jeanne, 1925, luc, rose)
    marry(luc, add("Marie", "F", 1928), 1950, add("Léa", "F", 1952), add("Yann", "M", 1955))
    return people
