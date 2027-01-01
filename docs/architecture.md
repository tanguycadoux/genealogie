# Architecture

Objectif : qu'une modification à un endroit n'entraîne pas de changements en cascade ailleurs. Chaque partie du code a une seule responsabilité, ne connaît que ce dont elle a besoin, et les dépendances vont toujours dans le même sens. Ces règles sont vérifiées automatiquement en CI (voir [Vérification](#vérification)).

Ce document dit les règles et leurs raisons. Le détail de chaque module (ce qu'il fait, comment, ses cas particuliers) est dans son commentaire d'en-tête, à tenir à jour avec lui. L'installation, les commandes et l'usage des pages sont dans le [README](../README.md).

## Vue d'ensemble

```
            Navigateur : un module JS par affichage
     ┌──────────────┬──────────────┬──────────────┬──────────────┐
     │ réseau       │ arbre        │ frise        │ carte        │   static/js/<affichage>/
     └──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┘
            │        contrat JSON (seule dépendance)     │
────────────┼──────────────┼──────────────┼──────────────┼──────── serveur Django
            ▼              ▼              ▼              ▼
   apps.core    apps.api    apps.gedcom    apps.geocoding      applications utilisatrices
   (pages)      (JSON)      (import)       (coordonnées)       indépendantes entre elles
        │           │            │               │
        └───────────┴─────┬──────┴───────────────┘
                          ▼
          apps.documents    apps.layouts                       extensions du domaine
                          │
                          ▼
                    apps.genealogy                             domaine
  admin (saisie) → services (parenté, événements, citations) → modèles → champs → dates
```

Une flèche signifie « peut importer ». Rien ne remonte : le domaine ignore qui l'utilise.

## Les couches

### Domaine : `apps.genealogy`

Le cœur : personnes, unions, filiations, événements, lieux, sources et citations. Il ne dépend d'aucune autre application du projet. À l'intérieur, cinq niveaux, du plus bas au plus haut :

- **`dates`** : les dates généalogiques incertaines, en **Python pur, sans Django**. On peut les tester et les faire évoluer sans toucher à la base.
- **`fields`** : les champs de modèle propres au domaine (stockage de ces dates).
- **`models`** : les modèles Django, et la recherche d'une personne par le nom.
- **`services`** : **la porte d'entrée pour lire l'arbre**. Les autres applications appellent ces services au lieu d'écrire leurs propres requêtes sur les liens familiaux : si la façon de stocker ces liens change, seuls les services changent. Le paquet a un fichier par sujet (liste en tête de `services/__init__.py`) et s'importe d'un bloc : `from apps.genealogy import services`.
- **`admin`** : la saisie, par l'administration de Django, en attendant des formulaires à nous. Personne ne l'importe.

Règles des services :

- Ils ne renvoient que des données (objets du modèle, dataclasses), jamais de HTML ni de JSON.
- Leur nombre de requêtes SQL ne dépend jamais du nombre de personnes, d'événements, de lieux ou de citations : il est fixe, ou borné par génération (par degré pour le réseau). Chaque service dit le sien, et un test le vérifie.
- Ce qui peut se calculer sans base s'écrit en Python pur, à part : la recherche d'un lien de parenté (`kinship`) et ses noms en français (`kinship_names`) travaillent sur des liens déjà chargés.

### Extensions du domaine : `apps.documents`, `apps.layouts`

Elles dépendent du domaine ; le domaine ne les connaît pas. Indépendantes entre elles, elles servent aux applications utilisatrices, par leurs `services`.

- **`apps.documents`** : les scans d'actes, photos et courriers, leurs liens avec l'arbre et ce qu'ils prouvent. Un document est **un seul fichier**. **Aucune URL ne sert `MEDIA_ROOT`** : seules les vues d'`apps.core` donnent les fichiers et leurs vignettes, pour qu'une future page de connexion les protège aussi. Cinq niveaux : `files`, `models`, `services`, `forms` (la page « preuves »), `admin`.
- **`apps.layouts`** : la **disposition des affichages**, un état d'affichage et non une donnée généalogique : l'effacer ne perd rien de l'arbre. Aujourd'hui, la place de chaque personne dans le graphe en réseau. Deux niveaux : `models`, `services`.

### Applications utilisatrices

Elles dépendent du domaine (et de ses extensions), **jamais les unes des autres**. Si deux d'entre elles ont besoin du même code, il descend dans le domaine, ou dans un module commun placé sous elles.

- **`apps.core`** : les pages HTML. Elles lisent l'arbre par `services` ; un modèle directement, seulement pour un objet seul (une personne par sa clé) ou une liste simple (la recherche par le nom). La page d'un affichage ne dessine rien : elle fournit son [point de montage](#le-point-de-montage) et un message `<noscript>`. Un réglage invalide dans l'adresse est ignoré, une personne inconnue donne une 404. Les liens de la fiche vers les affichages viennent de `views.displays()` : un nouvel affichage y ajoute le sien.
- **`apps.api`** : le JSON lu par les affichages, avec [django-ninja](https://django-ninja.dev/). Même règle de lecture que les pages. Trois niveaux :
  - **`schemas`** : [le contrat JSON](#le-contrat-json), **sans le domaine** ;
  - **`serializers`** : la conversion des objets du domaine en schémas, sans requête ;
  - **`api`** : les points d'accès sous `/api/v1/`, les erreurs en français, et **le point unique de l'accès** (`AUTH`, `DOCS_ACCESS`), ouvert aujourd'hui parce que l'outil est personnel et local. Les écritures exigent en plus le **jeton CSRF** (`WRITE_AUTH`) : une API ouverte ne doit pas se laisser modifier par une autre page du navigateur.
- **`apps.gedcom`** : l'import GEDCOM, par la commande `import_gedcom`. Trois niveaux :
  - **`reader`**, **`convert`** et **`report`**, en **Python pur** : lire la syntaxe, découper les valeurs, tenir le rapport. Le rapport ne décrit que la forme du fichier, jamais son contenu : on peut le copier sans exposer de données familiales ;
  - **`importer`** : la conversion en objets du domaine, en une transaction (tout ou rien). Ce que le domaine ne sait pas représenter va dans les notes, plutôt que d'être perdu ;
  - **`management`** : la commande.
- **`apps.geocoding`** : la recherche des coordonnées des lieux, par la commande `geocode_places` et depuis l'administration. Quatre niveaux :
  - **`http`**, en **Python pur** : un client minimal, qu'un faux remplace dans les tests ;
  - **`providers`** (en **Python pur** aussi), les fournisseurs derrière une même interface, à ajouter ou retirer dans `DEFAULT_PROVIDERS` ; et **`models`**, le cache de leurs réponses ;
  - **`geocoder`** : le choix du fournisseur, le cache et le délai d'une seconde. Une coordonnée saisie à la main ou importée n'est jamais remplacée ;
  - **`management`** et **`admin`**. C'est cette application qui étend la saisie des lieux, le domaine ne la connaissant pas : elle vient donc après `apps.genealogy` dans `INSTALLED_APPS`.

  **Ce qui sort** : seuls des noms de lieux (avec leur hiérarchie) et des codes INSEE sont envoyés, à geo.api.gouv.fr et nominatim.openstreetmap.org ; jamais de personne, de date ni de note.

### Configuration : `config`

Réglages et routes du projet. Elle connaît les applications (pour les installer et brancher leurs URL) ; les applications ne l'importent jamais : elles lisent les réglages par `django.conf.settings`.

## Les affichages et le contrat JSON

Les affichages (graphe en réseau, arbre, frise, carte) sont des modules JavaScript, un dossier chacun sous `static/js/`. Règles :

- **Un affichage ne lit que le contrat JSON de l'API.** Il ne connaît ni les modèles, ni les gabarits, ni les autres affichages.
- **Les affichages ne s'importent pas entre eux.** Un code commun va dans `static/js/shared/`, qui n'importe aucun affichage.
- **Modules ES natifs, sans outil de construction** (ni npm, ni bundler) : les fichiers sont servis tels quels et s'importent par des chemins relatifs. Node ne sert qu'à lancer des [tests](#tests).
- **Code tiers servi localement** (le projet fonctionne hors ligne, sans CDN), dans `static/vendor/<bibliothèque>/` : [D3.js](https://d3js.org/), [Leaflet](https://leafletjs.com/) et Leaflet.markercluster. Ces fichiers ne se modifient pas à la main : des scripts les copient après vérification (voir le README), et un test compare leur empreinte à `SHA256SUMS`.

### Le fond de carte

La carte est le seul affichage qui demande quelque chose à l'extérieur : les tuiles d'OpenStreetMap (`tile.openstreetmap.org`, URL dans `apps.core.views.MAP_TILES_URL`). **Ce qui sort du navigateur** : l'adresse IP, les zones et niveaux de zoom regardés, et l'origine du site (`Referer`, exigé par les [règles d'usage des tuiles](https://operations.osmfoundation.org/policies/tiles/)) ; ni l'adresse de la page, ni aucun nom ou date. Leur attribution reste affichée sur la carte.

### Le point de montage

Chaque affichage a une page HTML dans `apps.core` qui fournit un élément racine, le point de montage, et charge le module (`<script type="module" src="…/main.js">`). Le module ne connaît rien d'autre de la page :

- **ses attributs `data-*`** : les URL de l'API (`data-api`, `data-search`), la personne de départ et les réglages (`data-person`, `data-degrees`…), les URL des pages sous forme de gabarit, `{id}` étant remplacé par l'identifiant d'une personne (`data-person-url="/personnes/{id}/"`). Les URL viennent de `reverse()` : le module n'en écrit aucune en dur ;
- **les éléments `[data-role]` qu'il contient** (titre, commandes, zone du dessin, info-bulle, message d'état…), tous facultatifs. Leur balisage et leurs styles restent dans le gabarit, avec les composants communs (`components/button.html`, icônes) ; le module les remplit et y branche ses événements. Ce qui n'a de sens qu'avec JavaScript porte `hidden`, que le module retire.

Le module garde l'adresse de la page à jour par `history.pushState` (lien partageable, précédent et suivant du navigateur), avec les mêmes URL que celles servies par Django ; un état passager (la personne sélectionnée, `?selection=`) passe par `history.replaceState`, sans nouvelle entrée d'historique, et la page Django l'ignore. Il tient ses couleurs du thème, par les classes Tailwind qui en découlent (`fill-male-container`, `stroke-outline`…) : Tailwind lit aussi `static/js/**/*.js` (pas `static/vendor/`), les classes doivent donc y être écrites en entier.

### Les modules

Chaque dossier sépare de la même façon ce qui change pour des raisons différentes :

- **`main.js`**, le point d'entrée : il ne dit que ce qui est propre à l'affichage (l'URL de l'API et ses paramètres, sa disposition, ses réglages, son adresse) et le branche sur [le socle](#le-socle-commun) ;
- **les calculs** (disposition, dates, chemins), sans DOM ni bibliothèque de dessin : des fonctions pures, [testées](#tests) avec Node ;
- **`view.js`**, le dessin, avec D3 ou Leaflet, à partir de ces calculs ;
- **`details.js`**, ce que l'affichage ajoute au panneau de la personne (place dans le dessin, proches). Le balisage du panneau est dans le gabarit.

| Dossier | Affichage | Calculs | Particularité |
| --- | --- | --- | --- |
| `reseau/` | graphe en réseau | `graph.js`, `years.js` | sa disposition est enregistrée (`positions.js`), un seul plan pour tous les réseaux |
| `arbre/` | arbre classique et éventail des ancêtres | `layout.js`, `fan-layout.js`, `path.js` | deux vues de la même page, à la même interface : `view.js` et `fan-view.js` |
| `frise/` | frise verticale | `life.js`, `layout.js`, `notes.js` | son propre zoom, qui n'agit que sur les années |
| `carte/` | carte des lieux et migrations | `places.js`, `journeys.js` | deux pages (`main.js`, `migrations.js`) sur la même API et le même fond (`basemap.js`) |
| `document/`, `personnes/` | visionneuse, tableau des personnes | | de simples compléments à des pages qui s'affichent sans eux |

Seul le réseau enregistre quelque chose : ailleurs, les positions sont calculées à chaque chargement.

#### Le socle commun

Un geste commun ne s'écrit qu'une fois, dans `shared/` (#124) :

- `display.js` : la lecture des `data-*` et des `data-role`, l'état et l'adresse (`pushState`, `replaceState`, `popstate`), les chargements avec annulation, le message d'état, l'en-tête et Échap ;
- `selection.js` : la personne sélectionnée et le lien de parenté (réseau, arbre, frise) ;
- `panel.js` : le panneau de la personne, le même sur les trois (`carte/panel.js`, lui, est le panneau du lieu sélectionné sur les cartes) ;
- `gestures.js` : clic, Ctrl+clic, double-clic, clavier, survol et nom pour les lecteurs d'écran d'une personne dessinée (réseau, arbre, éventail, frise) ;
- `depth.js` : les curseurs de générations et de degrés.

`shared/` réunit aussi l'accès à l'API (`api.js`), la mise en forme des personnes (`people.js`), la recherche (`search.js`), l'outil « lien de parenté » (`kinship.js`), les boîtes et menus (`box.js`, `menu.js`), les années de naissance estimées (`birth-years.js`) et le dessin commun : la zone avec son zoom et son cadrage (`canvas.js`), l'info-bulle (`tooltip.js`), les couleurs, symboles et traits (`marks.js`), la vue d'ensemble et le zoom (`minimap.js`, ses calculs dans `minimap-geometry.js`). Ce que seules les deux pages de la carte partagent (la lignée affichée) est dans `carte/lineage.js`.

**La vue d'ensemble** (#164) est la même sur tous les affichages. Elle n'en connaît aucun : chacun lui passe un **adaptateur** (la partie visible, le centrage, le zoom, « Tout voir ») et des repères à dessiner, dans son propre repère (la scène du svg pour `canvas.js`, colonnes et années pour la frise, la projection de la carte au zoom 0 pour Leaflet). Les interface et champs sont décrits en tête de `minimap.js`. Son balisage est commun (`core/includes/minimap.html`) ; le gabarit la place dans un bloc en bas à gauche (`data-minimap-dock`), qui monte au-dessus de ce qui porte `data-minimap-avoid` (la feuille du panneau, sur petit écran).

**Un même geste fait la même chose** sur le réseau, l'arbre et la frise : un clic sélectionne, un double-clic recentre, Ctrl+clic choisit la seconde personne d'un lien de parenté, Échap ou un clic sur le fond ferme. Le chemin de parenté se montre sur l'affichage en cours. L'arbre et la frise n'ajoutent personne : ils nomment les absents et proposent le réseau, qui, lui, se complète.

### Le contrat JSON

Il est dans `apps/api/schemas.py`, une classe par objet. La documentation interactive en est tirée : **<http://127.0.0.1:8000/api/v1/docs>** donne chaque point d'accès, ses paramètres, leurs bornes et chaque champ (un test vérifie que tous sont décrits).

- **Graphe normalisé** : des listes à plat de personnes, d'unions et de filiations, reliées par leurs identifiants. Une personne atteinte par deux chemins (implexe) n'apparaît qu'une fois.
- **Schémas partagés** : un objet propre à un point d'accès hérite du schéma commun en ajoutant des champs (`TreePerson` étend `PersonSummary`, par exemple). Un champ commun a donc partout la même forme.
- **Générations** relatives à la personne centrale : 0 pour elle, positives vers les ascendants, négatives vers les descendants. C'est une liste, car un implexe peut placer une personne à plusieurs générations ; elle est vide pour un partenaire hors lignée.
- **Degré** (réseau) : un saut vers un parent, un enfant ou un conjoint. Les frères et sœurs sont donc à 2 degrés, par leurs parents.
- **Rien n'est perdu en silence** : une date non interprétée est donnée telle quelle, un événement sans lieu localisable est compté, et une réponse coupée à sa limite le dit (`truncated`).
- **Version** : dans l'URL, `/api/v1/`. Ajouter un champ ou une valeur possible reste en version 1, les affichages ignorant ce qu'ils ne connaissent pas. Retirer, renommer ou changer le sens d'un champ est incompatible : on adapte les affichages dans la même PR, ou on ouvre `/api/v2/` à côté, le temps de les migrer.
- **Changer le contrat est un acte délibéré** : `apps/api/tests/test_contract.py` compare des réponses complètes à celles écrites dans le test, et échoue à toute modification de forme.

Ainsi on peut changer le stockage sans toucher aux affichages, ou refaire la frise sans risquer de casser la carte.

## Gabarits et styles

- Gabarit de base : `templates/base.html` ; composants réutilisables : `templates/components/` (paramètres décrits en tête de chaque fichier).
- **Un balisage ne s'écrit qu'une fois.** Les composants (`templates/components/` : boutons, curseur avec sa valeur, « (?) » d'une aide, lien et menu de navigation) ne connaissent aucune page ; les menus de l'en-tête sont dans `templates/nav/`. Les pages d'affichage étendent `core/display.html` (pleine page, point de montage, message sans JavaScript) ; le réseau, l'arbre et la frise étendent `core/display_graph.html`, qui porte en plus le dessin, la boîte des commandes, le bloc du bas à gauche (vue d'ensemble, légende, aide) et le panneau de la personne : chaque page n'y remplit que ses blocs. Ce que partagent les deux cartes est dans `core/includes/`.
- **Styles répétés sans balisage commun** : un utilitaire dans `static/src/app.css`, comme `card` (carte de contenu) et `help-bubble` (bulle d'aide ou de légende).
- Couleurs : uniquement dans le bloc `@theme` de `static/src/app.css`. Les gabarits utilisent les classes qui en découlent (`bg-primary`, `text-on-surface`…), jamais de couleur en dur.
- **Éléments flottants : verre dépoli.** Tout ce qui flotte au-dessus d'un affichage (boîte de commandes, décompte, liste déroulante, info-bulle, feuille en bas d'écran sur téléphone) prend la classe `glass` (fond `--color-surface` à 70 % et `backdrop-filter: blur(25px)`, définis dans `static/src/app.css`), et non un fond opaque. Un élément positionné qui contient lui-même un élément flottant prend `glass-behind`. La carte (#18), le réseau (#106), l'arbre et l'éventail (#120) et la frise (#121) l'appliquent ; **les autres pages sont à passer à ce style** quand on les reprend, et toute nouvelle page le suit.
- **Affichage en pleine page** (réseau, arbre et éventail) : le dessin va jusqu'aux bords et la page ne défile pas ; la boîte principale est en haut à gauche (nom de la personne et croix, réglages, décompte, légende et aide ; repliée en bouton loupe sur un écran étroit ou bas, `shared/box.js` et la variante `roomy:`), le panneau en haut à droite (en bas sur petit écran), et la vue d'ensemble en bas à gauche. Les bulles de légende et d'aide s'ouvrent sous la boîte, ou par-dessus elle faute de place (`shared/bubble.js`). Le dessin se cadre entre la boîte et le panneau (`controls` et `panel` de `createCanvas()`). Le panneau qui s'ouvre ne cache pas la personne choisie (`keepVisible()`) ; sur l'arbre et l'éventail, tant qu'on n'a pas touché au dessin, celui-ci est recadré à côté, après le délai d'un double-clic si c'est un clic qui l'ouvre.
- La frise (#121) est elle aussi en pleine page, sa boîte et son bloc décalés après l'axe des années, et elle cadre le dessin à côté avec son propre calcul (`frise/view.js`).
- Un élément aux coins arrondis qui défile (panneau, liste déroulante) prend la classe `scroll-inset` (`static/src/app.css`) : sa barre de défilement reste à l'intérieur des coins.
- Unités en `rem` / `em` plutôt qu'en `px` (sauf bordures fines).
- Icônes : Material Symbols Rounded, servies localement, via `components/icon.html`.
- Liens externes : nouvel onglet et icône `open_in_new` (gérés par `components/button.html`).

## Tests

Chaque règle se teste une fois, au niveau qui la porte ; les niveaux au-dessus ne testent que ce qu'ils ajoutent. Un dossier `tests/` par application, avec pytest.

| Quoi | Où | Ce qu'on y vérifie |
| --- | --- | --- |
| Python pur (`dates`, `kinship`, `reader`, `providers`…) | l'application | les règles, sans base de données ni réseau |
| Domaine et extensions | `apps/genealogy/tests/`, `apps/documents/tests/`, `apps/layouts/tests/` | les services et les modèles, sans passer par les vues ; le nombre de requêtes sur plusieurs tailles de données |
| Saisie (`admin`) | l'application | ce qu'elle ajoute aux modèles : erreurs affichées, dates en français, recherche, nombre de requêtes |
| API | `apps/api/tests/` | la forme des réponses, le passage des paramètres, les erreurs, le nombre de requêtes |
| Pages | `apps/core/tests/` | le contenu, les 404, le nombre de requêtes ; pour un affichage, son point de montage |
| Calculs des affichages | `tests/js/` | avec `node --test` |
| Affichages dans un navigateur | `tests/browser/` | avec Playwright : aucune erreur, dessin visible en entier, gestes communs |

- Les tests ne font **aucun appel réseau** et n'emploient que des familles fictives.
- Ceux du JavaScript ont leur propre tâche de CI. Node et Playwright ne servent qu'à eux : ni l'application, ni `pytest` seul n'en ont besoin. Un nouveau module de calcul a ses tests ; un nouvel affichage s'ajoute à `GRAPHS` ou à `MAPS` (`tests/browser/test_displays.py`).
- Le HTML des pages est validé par le Nu Html Checker du W3C, **en local**, le service en ligne recevant sinon des données familiales. Chaque nouvelle page s'ajoute à `PAGES` (`apps/core/tests/test_html_validation.py`) dans la PR qui la crée, avec ses états notables (vide, limitée, sans dates…).

## Vérification

Les règles de dépendances entre applications Python sont écrites dans `pyproject.toml` (section `[tool.importlinter]`) et vérifiées par [import-linter](https://import-linter.readthedocs.io/) :

```bash
lint-imports
```

La CI lance cette commande à chaque PR. Contrats actuels :

1. **Couches** : `apps.genealogy` en bas, `apps.documents` et `apps.layouts` au-dessus (indépendantes entre elles), puis `apps.core`, `apps.api`, `apps.gedcom` et `apps.geocoding`, indépendantes entre elles.
2. **Configuration** : aucune application n'importe `config`.
3. **Dates en Python pur** : `apps.genealogy.dates` n'importe pas Django (#5).
4. **Niveaux internes du domaine** : `admin` au-dessus de `services`, au-dessus de `models`, au-dessus de `fields`, au-dessus de `dates` ; un niveau n'importe jamais un niveau supérieur (#10). `admin` y figure (#9) pour garantir que rien, dans le domaine, ne dépend de l'interface de saisie.
5. **Import GEDCOM en Python pur** : `apps.gedcom.reader`, `convert` et `report` n'importent ni Django ni le domaine (#11).
6. **Niveaux internes de l'import** : `management` au-dessus d'`importer`, au-dessus de `reader`, `convert` et `report`, indépendants entre eux (#11).
7. **Géocodage en Python pur** : `apps.geocoding.http` et `providers` n'importent ni Django ni le domaine (#12).
8. **Niveaux internes du géocodage** : `admin` et `management` au-dessus de `geocoder`, au-dessus de `models` et `providers`, au-dessus de `http` ; deux modules d'un même niveau sont indépendants entre eux (#12).
9. **Contrat de l'API sans le domaine** : `apps.api.schemas` n'importe ni `apps.genealogy` (#13) ni `apps.layouts` (#53). Le contrat ne bouge pas quand le domaine change ; seule la conversion (`serializers`) s'adapte. Les bornes communes (taille d'un lot de positions, coordonnée la plus grande) y sont recopiées, et un test vérifie qu'elles restent égales.
10. **Niveaux internes des dispositions** : `services` au-dessus de `models` (#53).
11. **Niveaux internes des documents** : `admin` au-dessus de `forms`, au-dessus de `services`, au-dessus de `models`, au-dessus de `files` (#21, #22, #98).
12. **Niveaux internes de l'API** : `api` au-dessus de `serializers`, au-dessus de `schemas` (#13).
13. **Parenté en Python pur** : `apps.genealogy.kinship` et `kinship_names` n'importent pas Django (#64).
14. **Niveaux internes des services du domaine** : les sujets (`timeline`, `geography`, `neighbourhood`, `profile`, `kinship_path`), indépendants entre eux, au-dessus de `lineage`, au-dessus de `relatives`, au-dessus de `common` (#135).

Les modules JavaScript des affichages ont leur propre vérification, un test pytest (`apps/core/tests/test_js_architecture.py`, lancé avec les autres) qui lit les `import` de chaque fichier de `static/js/` :

- un affichage (`static/js/<affichage>/`) n'importe que ses propres fichiers, `shared/` et `static/vendor/` ;
- `shared/` n'importe que `shared/` et `static/vendor/` ;
- tout import est relatif et mène à un fichier existant : ni paquet npm (pas de construction), ni URL (pas de CDN).

Le même fichier vérifie que les copies locales de D3, Leaflet et Leaflet.markercluster n'ont pas changé depuis leur vérification (leur fichier `SHA256SUMS`).

## Ajouter une application

1. La créer dans `apps/` (`python manage.py startapp <nom> apps/<nom>`, puis `name = "apps.<nom>"` dans son `apps.py`, identifiants en anglais) et l'ajouter à `INSTALLED_APPS` (`config/settings.py`).
2. Décider de sa place dans les couches et l'ajouter au contrat dans `pyproject.toml`. Ce qui ne relève pas de la généalogie (un état d'affichage, par exemple) ne va pas dans le domaine : c'est une extension (comme `apps.layouts`, #53), au-dessus de lui et sous les applications qui l'utilisent. Si elle a plusieurs niveaux internes, un contrat de plus les décrit.
3. Mettre à jour ce document.
