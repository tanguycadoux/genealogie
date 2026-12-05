# Architecture

Objectif : qu'une modification à un endroit n'entraîne pas de changements en cascade ailleurs. Chaque partie du code a une seule responsabilité, ne connaît que ce dont elle a besoin, et les dépendances vont toujours dans le même sens. Ces règles sont vérifiées automatiquement en CI (voir [Vérification](#vérification)).

## Vue d'ensemble

```
            Navigateur : un module JS par affichage
     ┌──────────────┬──────────────────┬──────────────┐
     │ arbre        │ frise            │ carte        │   static/js/<affichage>/
     └──────┬───────┴────────┬─────────┴──────┬───────┘
            │      contrat JSON (seule dépendance)     │
────────────┼──────────────────┼──────────────────┼──────────── serveur Django
            ▼                  ▼                  ▼
   apps.core    apps.api    apps.gedcom    apps.geocoding      applications utilisatrices
   (pages)      (JSON)      (import)       (coordonnées)       indépendantes entre elles
        │           │            │               │
        └───────────┴─────┬──────┴───────────────┘
                          ▼
                    apps.documents                             extension du domaine
                          │
                          ▼
                    apps.genealogy                             domaine
  admin (saisie) → services (parenté, citations) → modèles → champs → dates
```

Une flèche signifie « peut importer ». Rien ne remonte : le domaine ignore qui l'utilise.

## Les couches

### Domaine : `apps.genealogy`

Le cœur : personnes, unions, filiations, événements, lieux, sources et citations (M2). Il ne dépend d'aucune autre application du projet. À l'intérieur, cinq niveaux, du plus bas au plus haut :

- **`dates`** : les dates généalogiques incertaines (#5), en **Python pur, sans Django**. On peut les tester et les faire évoluer sans toucher à la base.
- **`fields`** : les champs de modèle propres au domaine (stockage des dates généalogiques). Ils utilisent `dates`.
- **`models`** : les modèles Django. Ils peuvent utiliser `fields` et `dates`.
- **`services`** : les requêtes de lecture de l'arbre. D'une part la parenté (#10) : parents, enfants, conjoints, fratrie (germaine, demi-, adoptive ou incertaine quand la nature de la filiation est inconnue), ascendants et descendants sur *n* générations. D'autre part les citations qui appuient une personne ou une union, celles de leurs événements comprises (#8). C'est **la porte d'entrée pour lire l'arbre** : les autres applications appellent ces services au lieu d'écrire leurs propres requêtes ORM sur les liens familiaux. Si la façon de stocker ces liens change, seuls les services changent. Les services ne renvoient que des données (objets du modèle, dataclasses), jamais de HTML ni de JSON, et leur nombre de requêtes SQL est borné par génération, pas par personne ni par citation (vérifié par les tests).
- **`admin`** : la saisie des données par l'administration de Django (#9), en attendant de vraies vues. Elle s'appuie sur les modèles et n'est importée par personne (Django la découvre seul). Ses listes et ses autocomplétions font un nombre de requêtes fixe, quel que soit le nombre de lignes (vérifié par les tests). Les titres de l'administration sont définis dans `config/urls.py`, qui connaît déjà le site d'administration.

### Extension du domaine : `apps.documents`

Documents et fichiers rattachés aux personnes et aux événements (M8). Dépend du domaine ; le domaine ne la connaît pas.

### Applications utilisatrices

Elles dépendent du domaine (et des documents), **jamais les unes des autres** :

- **`apps.core`** : pages HTML (accueil, fiche personne, pages qui accueillent les affichages).
- **`apps.api`** : le JSON lu par les affichages (M4).
- **`apps.gedcom`** : l'import GEDCOM (#11). Il crée des objets du domaine et n'est utilisé par personne.
- **`apps.geocoding`** : la recherche de coordonnées des lieux (#12).

Si deux d'entre elles ont besoin du même code, ce code descend dans le domaine (ou dans un module commun placé sous elles), au lieu qu'elles s'importent l'une l'autre.

### Configuration : `config`

Réglages et routes du projet. Elle connaît les applications (pour les installer et brancher leurs URL) ; les applications ne l'importent jamais : elles lisent les réglages par `django.conf.settings`.

## Les affichages et le contrat JSON

Les trois affichages (arbre, frise, carte) sont des modules JavaScript, un dossier chacun sous `static/js/`. Règles :

- **Un affichage ne lit que le contrat JSON de l'API.** Il ne connaît ni les modèles, ni les gabarits, ni les autres affichages.
- **Les affichages ne s'importent pas entre eux.** Un code commun (formatage des dates, couleurs…) va dans un module partagé, `static/js/shared/`, qui n'importe aucun affichage.
- **Le contrat JSON est documenté et testé** (M4). Le changer est un acte délibéré : on adapte alors l'API et les affichages qui l'utilisent, dans la même PR.

Ainsi on peut changer le stockage sans toucher aux affichages, ou refaire la frise sans risquer de casser la carte.

## Gabarits et styles

- Gabarit de base : `templates/base.html` ; composants réutilisables : `templates/components/` (paramètres décrits en tête de chaque fichier).
- Couleurs : uniquement dans le bloc `@theme` de `static/src/app.css`. Les gabarits utilisent les classes qui en découlent (`bg-primary`, `text-on-surface`…), jamais de couleur en dur.
- Unités en `rem` / `em` plutôt qu'en `px` (sauf bordures fines).
- Icônes : Material Symbols Rounded, servies localement, via `components/icon.html`.
- Liens externes : nouvel onglet et icône `open_in_new` (gérés par `components/button.html`).

## Tests

- Un dossier `tests/` par application, avec pytest.
- Le domaine se teste sans passer par les vues ; les dates (`dates`) se testent sans base de données. Seule la saisie (`admin`) se teste par ses pages, pour ce qu'elle ajoute aux modèles : affichage des erreurs, dates en français, recherche, nombre de requêtes. Une règle déjà vérifiée sur le modèle n'y est pas retestée.
- Le contrat JSON a ses propres tests (M4) : un changement de forme fait échouer un test.
- Le HTML des pages principales est validé par le Nu Html Checker du W3C, **en local** (`apps/core/tests/test_html_validation.py`, validateur installé par `python manage.py install_validator` ; voir le README). Erreurs et avertissements font échouer le test ; il est ignoré si le validateur est absent, sauf en CI (`REQUIRE_HTML_VALIDATOR=1`). Chaque nouvelle page s'ajoute à la liste `PAGES` du test, dans la PR qui la crée ; la clôture d'un milestone qui touche au HTML vérifie que cette liste couvre bien ses pages. Les pages de l'administration de Django n'y sont pas : le validateur n'y relève que des défauts du balisage propre à Django (tableaux de la barre latérale, option vide des listes à autocomplétion), que le projet ne maîtrise pas.

## Vérification

Les règles de dépendances entre applications Python sont écrites dans `pyproject.toml` (section `[tool.importlinter]`) et vérifiées par [import-linter](https://import-linter.readthedocs.io/) :

```bash
lint-imports
```

La CI lance cette commande à chaque PR. Contrats actuels :

1. **Couches** : `apps.genealogy` en bas, `apps.documents` au-dessus, puis `apps.core`, `apps.api`, `apps.gedcom` et `apps.geocoding`, indépendantes entre elles. Une couche encore inexistante (`apps.documents`, `apps.api`, `apps.gedcom`, `apps.geocoding`) est notée entre parenthèses dans `pyproject.toml` : la règle s'appliquera dès sa création.
2. **Configuration** : aucune application n'importe `config`.
3. **Dates en Python pur** : `apps.genealogy.dates` n'importe pas Django (#5).
4. **Niveaux internes du domaine** : `admin` au-dessus de `services`, au-dessus de `models`, au-dessus de `fields`, au-dessus de `dates` ; un niveau n'importe jamais un niveau supérieur (#10). `admin` y figure (#9) pour garantir que rien, dans le domaine, ne dépend de l'interface de saisie.

À ajouter quand le code correspondant arrivera (dans la PR qui le crée) :

- avec les affichages (M5 à M7) : une vérification que les modules de `static/js/` ne s'importent pas entre eux.

## Ajouter une application

1. La créer dans `apps/` (`python manage.py startapp <nom> apps/<nom>`, puis `name = "apps.<nom>"` dans son `apps.py`).
2. Décider de sa place dans les couches et l'ajouter au contrat dans `pyproject.toml`.
3. Mettre à jour ce document.
