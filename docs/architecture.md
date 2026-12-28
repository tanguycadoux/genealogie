# Architecture

Objectif : qu'une modification à un endroit n'entraîne pas de changements en cascade ailleurs. Chaque partie du code a une seule responsabilité, ne connaît que ce dont elle a besoin, et les dépendances vont toujours dans le même sens. Ces règles sont vérifiées automatiquement en CI (voir [Vérification](#vérification)).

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

Le cœur : personnes, unions, filiations, événements, lieux, sources et citations (M2). Il ne dépend d'aucune autre application du projet. À l'intérieur, cinq niveaux, du plus bas au plus haut :

- **`dates`** : les dates généalogiques incertaines (#5), en **Python pur, sans Django**. On peut les tester et les faire évoluer sans toucher à la base.
- **`fields`** : les champs de modèle propres au domaine (stockage des dates généalogiques). Ils utilisent `dates`.
- **`models`** : les modèles Django. Ils peuvent utiliser `fields` et `dates`. La recherche par le nom y est aussi : `Person.search_name`, les prénoms et le nom sans accents ni casse (`normalize_search_text`), tenu à jour par `save()`, `bulk_create()` et `bulk_update()` (l'import GEDCOM passe par `bulk_create`), et `Person.objects.search(q)`, qui exige chaque mot de `q` (« eloise » trouve Éloïse). Une colonne normalisée plutôt qu'une fonction SQL : SQLite ne sait ni retirer les accents, ni ignorer la casse hors ASCII, et la colonne marche avec toute base.
- **`services`** : les requêtes de lecture de l'arbre. D'abord la parenté (#10) : parents, enfants, conjoints, fratrie (germaine, demi-, adoptive ou incertaine quand la nature de la filiation est inconnue), ascendants et descendants sur *n* générations, arbre centré sur une personne (ascendants, descendants, toutes les unions de la lignée et leurs partenaires, #13), avec préchargement des événements principaux (naissance, décès… et mariage). Puis les événements datés et les lieux (#14) : la descendance d'un ancêtre avec tous les événements de chacun et de leurs unions, pour la frise (`descendants_timeline`) ; les événements localisables de toute la base ou d'une lignée, pour la carte (`event_map`), chacun placé sur son lieu ou, s'il n'a pas de coordonnées, sur le lieu englobant le plus proche qui en a, la hiérarchie des lieux étant chargée niveau par niveau. Puis le voisinage familial d'une personne sur *n* degrés, ou toute la base, pour le graphe en réseau (`network`, #43 ; voir [Le contrat JSON](#le-contrat-json) pour la définition du degré), parcouru niveau par niveau. Enfin les citations qui appuient une personne ou une union, celles de leurs événements comprises (#8). Pour la fiche personne (#15), `person_profile` réunit en un nombre de requêtes fixe ses événements (lieux et participants chargés), ses parents, sa fratrie, ses unions avec leurs événements et leurs enfants, et les citations de tout cela. C'est **la porte d'entrée pour lire l'arbre** : les autres applications appellent ces services au lieu d'écrire leurs propres requêtes ORM sur les liens familiaux. Si la façon de stocker ces liens change, seuls les services changent. Les services ne renvoient que des données (objets du modèle, dataclasses), jamais de HTML ni de JSON, et leur nombre de requêtes SQL est borné par génération (par degré pour le réseau), jamais proportionnel au nombre de personnes, d'événements, de lieux ou de citations (vérifié par les tests).
- **`admin`** : la saisie des données par l'administration de Django (#9), en attendant des formulaires de saisie à nous (les pages de `apps.core` ne font que lire). Elle s'appuie sur les modèles et n'est importée par personne (Django la découvre seul). Ses listes et ses autocomplétions font un nombre de requêtes fixe, quel que soit le nombre de lignes (vérifié par les tests). Les titres de l'administration sont définis dans `config/urls.py`, qui connaît déjà le site d'administration.

### Extensions du domaine : `apps.documents`, `apps.layouts`

Elles dépendent du domaine ; le domaine ne les connaît pas. Indépendantes entre elles, elles servent aux applications utilisatrices.

- **`apps.documents`** : documents et fichiers rattachés aux personnes et aux événements (M9).
- **`apps.layouts`** : la **disposition des affichages** (#53), un état d'affichage et non une donnée généalogique : l'effacer ne perd rien de l'arbre. Aujourd'hui, la place de chaque personne dans le graphe en réseau (`NetworkPosition` : `x`, `y`, date de mise à jour), un seul plan pour tous les réseaux, quelle que soit la personne centrale ; une position par personne au plus, effacée avec elle. Deux niveaux : `models`, puis `services`, la porte d'entrée (lecture des positions d'un ensemble de personnes, écriture groupée, réinitialisation), en un nombre de requêtes fixe quel que soit le nombre de positions (vérifié par les tests). Pas d'administration : la page du réseau suffit.

### Applications utilisatrices

Elles dépendent du domaine (et de ses extensions), **jamais les unes des autres** :

- **`apps.core`** : pages HTML (#15, #42), qui ne dépendent que du domaine et lisent l'arbre par `services` (un modèle directement, seulement pour une personne par sa clé ou la recherche par le nom) :
  - l'accueil (`/`) : recherche d'une personne par le nom (`?q=`, formulaire GET, sans JavaScript, accents et casse ignorés), 50 résultats au plus, chacun lié à sa fiche ; deux requêtes SQL ;
  - la fiche personne (`/personnes/<id>/`) : identité, événements en ordre chronologique (dates en français, lieux complets, participants), parents, unions avec leurs événements et leurs enfants, fratrie, sources ; chaque personne citée mène à sa fiche ; nombre de requêtes fixe (la personne, puis celles de `person_profile`, vérifié par les tests) ; 404 (`templates/404.html`) pour une personne inconnue ;
  - la zone « Affichages » de la fiche : les liens vers les affichages centrés sur la personne, fournis par `views.displays()`. C'est le point d'extension des affichages : chacun y ajoute son lien quand sa page existe (le graphe en réseau, #42, l'arbre, #16, la frise, #17, puis la carte, #18) ; si la liste est vide, la zone n'est pas affichée ;
  - les pages des affichages : le graphe en réseau (#42), `/reseau/` (réseau entier) et `/reseau/<id>/?degres=N` (centré sur une personne ; degrés de 1 à 10, ignorés s'ils sont invalides ; 404 pour une personne inconnue), avec un lien « Réseau » dans l'en-tête ; l'arbre classique (#16), `/arbre/` (choix de la personne par la recherche) et `/arbre/<id>/?ascendants=N&descendants=N&fratrie=oui|non` (générations de 0 à 10, fratrie montrée par défaut ; réglages invalides ignorés ; 404 pour une personne inconnue), avec un lien « Arbre » dans l'en-tête ; la frise (#17), `/frise/` et `/frise/<id>/?ascendants=N&descendants=N&conjoints=oui|non` (mêmes principes, avec un lien « Frise » dans l'en-tête ; centrée sur une personne, avec `?ascendants=N` en plus, 3 par défaut côté page comme l'arbre). La carte (#18) a `/carte/` (tous les lieux) et `/carte/<id>/?branche=ascendants|descendants&generations=N`, avec un lien « Carte » dans l'en-tête. Une telle page ne dessine rien : elle étend `base.html`, charge le module de l'affichage et lui fournit son **point de montage** (voir [Les affichages](#les-affichages-et-le-contrat-json)), avec un message `<noscript>` qui renvoie à la recherche ; deux requêtes SQL au plus (la personne centrale et ses dates) ;
  - les filtres de gabarit (`templatetags/fiche.py` : années de vie, intitulé d'un événement, nature d'un lien de fratrie) ne font que mettre en forme des objets déjà chargés.
- **`apps.api`** : le JSON lu par les affichages (M4), avec [django-ninja](https://django-ninja.dev/) (#13). Elle ne dépend que du domaine et de la disposition des affichages (`apps.layouts`, par ses `services`), et ne lit l'arbre que par `services` ; elle ne lit directement un modèle que pour un objet seul (une personne par sa clé) ou une liste simple (recherche par le nom). Trois niveaux, du plus bas au plus haut :
  - **`schemas`** : **le contrat JSON**, en schémas Pydantic (`ninja.Schema`), **sans le domaine** : les valeurs possibles (sexe, types d'union, de filiation, qualificatifs de date…) y sont recopiées, et un test vérifie qu'elles couvrent celles du domaine. Voir [Le contrat JSON](#le-contrat-json).
  - **`serializers`** : la conversion des objets du domaine en schémas, sans requête (les objets arrivent chargés par les services).
  - **`api`** : les points d'accès, montés sous `/api/v1/` par `config/urls.py`, les erreurs en JSON et en français, et **le point unique de l'accès** (`AUTH`, `DOCS_ACCESS`) : ouvert aujourd'hui (outil personnel, en local) ; pour réserver l'API aux personnes connectées, il suffira d'y mettre l'authentification par session de django-ninja (`django_auth`), dont tous les points d'accès, présents et à venir, hériteront. Les écritures (positions du graphe en réseau, par `apps.layouts.services`) passent par `WRITE_AUTH`, qui exige en plus le **jeton CSRF** de Django (cookie `csrftoken`, en-tête `X-CSRFToken`) puis applique `AUTH` : django-ninja ne vérifie ce jeton qu'avec une authentification par cookie, et une API ouverte ne doit pas se laisser modifier par une autre page du navigateur.
- **`apps.gedcom`** : l'import GEDCOM (#11), par la commande `python manage.py import_gedcom` (voir le README). Il crée des objets du domaine et n'est utilisé par personne. Trois niveaux, du plus bas au plus haut :
  - **`reader`**, **`convert`** et **`report`**, en **Python pur, sans Django ni domaine** : le lecteur transforme le texte en arbre d'enregistrements (encodage et BOM, fins de ligne, niveaux, `CONT`/`CONC`) sans rien savoir du sens des balises ; `convert` découpe les valeurs (noms, lieux selon le `FORM` de l'en-tête, coordonnées) ; `report` tient les nombres et les avertissements. Les messages du rapport ne décrivent que la forme du fichier (balise, ligne, xref), jamais son contenu.
  - **`importer`** : convertit l'arbre en objets du domaine, en une transaction (tout ou rien), avec un nombre de requêtes SQL fixe quel que soit le nombre de personnes (`bulk_create` par type, lieux créés niveau par niveau ; vérifié par les tests).
  - **`management`** : la commande, qui lit le fichier, appelle l'import et affiche le rapport.

  Choix de conversion : ce que le domaine ne sait pas représenter va dans les notes de l'objet (heure de naissance, cause de décès, autres noms, date de l'acte cité…) ; les codes de lieux du `FORM` ne deviennent pas des lieux : le code INSEE est conservé sur la commune (`Place.insee_code`, utile au géocodage), le code postal, commun à plusieurs communes, ne l'est pas ; les médias (`OBJE`) ne sont pas importés (M9, #20), mais personnes, unions et sources gardent leur `gedcom_id` pour qu'on puisse les y rattacher plus tard en relisant le fichier.
- **`apps.geocoding`** : la recherche de coordonnées des lieux (#12), par la commande `python manage.py geocode_places` et depuis l'administration des lieux (voir le README). Quatre niveaux, du plus bas au plus haut :
  - **`http`**, en **Python pur, sans Django ni domaine** : un client HTTP minimal (`urllib.request`, délai d'attente, User-Agent générique `genealogie-geocodage/1.0`) qui renvoie du JSON ou lève une erreur typée : introuvable (404), refus (429, 403), erreur passagère (réseau, 5xx, JSON illisible).
  - **`providers`** et **`models`**, indépendants entre eux. `providers`, en **Python pur** lui aussi : les fournisseurs de coordonnées, derrière une même interface (`query(place)` construit la requête, `lookup(query, http)` renvoie les coordonnées ou rien). Dans l'ordre : l'[API Découpage administratif](https://geo.api.gouv.fr/decoupage-administratif) pour une commune qui a un code INSEE (résultat exact, sans clé) ; sinon [Nominatim](https://nominatim.org/) (OpenStreetMap) avec le nom complet du lieu et de ses lieux englobants, restreint au pays (`countrycodes`) quand le dernier niveau est un pays connu. Ajouter ou retirer un fournisseur, c'est modifier la liste `DEFAULT_PROVIDERS`. `models` : le cache des réponses (`GeocodingCache`, une ligne par fournisseur et requête normalisée, « rien trouvé » compris).
  - **`geocoder`** : pour un lieu, consulte les fournisseurs dans l'ordre jusqu'au premier qui trouve ; lit d'abord le cache, n'appelle le réseau qu'en cas d'absence, après le délai d'une seconde par fournisseur (injectable, pour des tests instantanés) ; écrit les coordonnées arrondies à 6 décimales avec l'origine « géocodée », et seulement si `Place.can_be_geocoded` : une coordonnée saisie à la main ou importée n'est jamais remplacée.
  - **`management`** et **`admin`** : la commande, et l'extension de la saisie des lieux. Le domaine ne connaît pas le géocodage : c'est `apps/geocoding/admin.py` qui désenregistre `Place` et réenregistre une sous-classe de `PlaceAdmin` avec l'action « Géocoder les lieux sélectionnés » (20 lieux au plus par action) et un bouton « Géocoder » sur la fiche. Retirer l'application rend la saisie d'origine ; elle doit donc venir après `apps.genealogy` dans `INSTALLED_APPS`.

  **Ce qui sort** : seuls des noms de lieux (avec leur hiérarchie) et des codes INSEE sont envoyés, à geo.api.gouv.fr et nominatim.openstreetmap.org ; jamais de personne, de date ni de note. Les tests ne font aucun appel réseau (faux client HTTP, `urlopen` bloqué).

Si deux d'entre elles ont besoin du même code, ce code descend dans le domaine (ou dans un module commun placé sous elles), au lieu qu'elles s'importent l'une l'autre.

### Configuration : `config`

Réglages et routes du projet. Elle connaît les applications (pour les installer et brancher leurs URL) ; les applications ne l'importent jamais : elles lisent les réglages par `django.conf.settings`.

## Les affichages et le contrat JSON

Les affichages (graphe en réseau, arbre, frise, carte) sont des modules JavaScript, un dossier chacun sous `static/js/`. Règles :

- **Un affichage ne lit que le contrat JSON de l'API.** Il ne connaît ni les modèles, ni les gabarits, ni les autres affichages.
- **Les affichages ne s'importent pas entre eux.** Un code commun (formatage des dates, couleurs…) va dans un module partagé, `static/js/shared/`, qui n'importe aucun affichage.
- **Le contrat JSON est documenté et testé** (M4). Le changer est un acte délibéré : on adapte alors l'API et les affichages qui l'utilisent, dans la même PR.
- **Modules ES natifs, sans outil de construction** (ni Node, ni npm, ni bundler) : les fichiers de `static/js/` sont servis tels quels et s'importent par des chemins relatifs (`import { getJSON } from "../shared/api.js"`). Le code est commenté en français et reste simple : il n'y a pas de tests JavaScript ; la logique testable (contrat, paramètres, pages) est côté serveur.
- **Code tiers servi localement** (le projet fonctionne hors ligne, sans CDN), dans `static/vendor/<bibliothèque>/`, avec sa licence et une empreinte vérifiée. Aujourd'hui [Leaflet](https://leafletjs.com/) 1.9 et Leaflet.markercluster 1.5 (`static/vendor/leaflet/`, `static/vendor/leaflet.markercluster/`, scripts UMD qui définissent `globalThis.L`, copiés par `scripts/update-leaflet.sh`) pour la carte, et [D3.js](https://d3js.org/) v7 (`static/vendor/d3/d3.min.js`, bundle UMD qui définit `globalThis.d3` quand on l'importe), copié par `scripts/update-d3.sh` depuis le registre npm après vérification de l'empreinte SHA-512 publiée (voir le README) ; `SHA256SUMS` note l'empreinte du fichier copié, vérifiée par un test. On ne modifie jamais ces fichiers à la main.

### Le fond de carte

La carte est le seul affichage qui demande quelque chose à l'extérieur : les tuiles d'OpenStreetMap (`tile.openstreetmap.org`, URL dans `apps.core.views.MAP_TILES_URL`). **Ce qui sort du navigateur** : l'adresse IP, les zones et niveaux de zoom regardés, et l'origine du site (`Referer`, exigé par les [règles d'usage des tuiles](https://operations.osmfoundation.org/policies/tiles/)) ; ni l'adresse de la page, ni aucun nom ou date. Leur attribution reste affichée sur la carte.

### Le point de montage

Chaque affichage a une page HTML dans `apps.core` qui fournit un élément racine, le point de montage, et charge le module (`<script type="module" src="…/main.js">`). Le module ne connaît rien d'autre de la page :

- **ses attributs `data-*`** : les URL de l'API (`data-api`, `data-search`), la personne de départ et les réglages (`data-person`, `data-degrees`…), les URL des pages sous forme de gabarit, `{id}` étant remplacé par l'identifiant d'une personne (`data-person-url="/personnes/{id}/"`). Les URL viennent de `reverse()` : le module n'en écrit aucune en dur ;
- **les éléments `[data-role]` qu'il contient** (titre, commandes, zone du dessin, info-bulle, message d'état…), tous facultatifs. Leur balisage et leurs styles restent dans le gabarit, avec les composants communs (`components/button.html`, icônes) ; le module les remplit et y branche ses événements. Ce qui n'a de sens qu'avec JavaScript porte `hidden`, que le module retire.

Le module garde l'adresse de la page à jour par `history.pushState` (lien partageable, précédent et suivant du navigateur), avec les mêmes URL que celles servies par Django ; un état passager (la personne sélectionnée, `?selection=`) passe par `history.replaceState`, sans nouvelle entrée d'historique, et la page Django l'ignore. Il tient ses couleurs du thème, par les classes Tailwind qui en découlent (`fill-male-container`, `stroke-outline`…) : Tailwind lit aussi `static/js/**/*.js` (pas `static/vendor/`), les classes doivent donc y être écrites en entier.

### Les modules

- **`static/js/shared/`** : le code commun, qui n'importe aucun affichage. `api.js` lit l'API (`getJSON`, erreurs en français tirées du champ `detail`, annulation d'une requête devenue inutile), y écrit (`sendJSON`, avec le jeton CSRF de la page) et remplit les gabarits d'URL (`urlFor`) ; `people.js` met en forme les objets du contrat (dates de vie à partir des dates françaises fournies par l'API, années de vie en bref, lignes d'une info-bulle, sexe, intitulés des unions, des filiations et des liens de fratrie) ; `search.js` branche la recherche d'une personne par le nom (`/api/v1/personnes`), pour les affichages qui se centrent sur une personne.
- **`static/js/reseau/`** : le graphe en réseau (#42), avec D3 sur `GET /api/v1/reseau` (et `/api/v1/personnes` pour sa recherche, `PUT` et `DELETE /api/v1/reseau/positions` pour sa disposition, #53) :
  - `main.js` lit le point de montage, tient l'état (personne centrale, degrés, sélection), l'historique et les commandes (dont « Réinitialiser la disposition », avec confirmation) ;
  - `graph.js` : la réponse en nœuds (personnes, unions) et arêtes (partenaire → union, union → enfant), chaque nœud partant de sa place affichée (recentrage), sinon de sa position enregistrée, sinon de la place que lui donne `years.js` ; l'index de la famille chargée, les proches d'une personne (parents, conjoints, enfants, frères et sœurs) et son **réseau proche** à *n* pas, un pas menant d'une personne à tous les membres (partenaires et enfants) des unions dont elle est partenaire ou enfant : portée 1 = parents, frères et sœurs, conjoints, enfants ;
  - `years.js`, sans dépendance : la distance de chaque nœud au centre (l'année en cours), proportionnelle aux années écoulées depuis la naissance, estimée d'après les proches si elle est inconnue ; et une place de départ sur ce cercle, près des voisins déjà placés, sinon dans le secteur de sa branche ;
  - `view.js` dessine avec D3 un **graphe de forces** dans un plan commun à tous les réseaux (liens, répulsion, collisions, attraction vers le cercle de l'année de naissance), sur des cercles de repère tous les 50 ans : zoom, glisser une personne pour réorganiser le graphe (relâchée, elle reste soumise aux forces), info-bulle, sélection et atténuation hors du réseau proche. Quand toutes les personnes ont déjà une place, le graphe s'affiche tel quel, sans que les forces le défassent ; `prefers-reduced-motion` : positions calculées d'avance et graphe immobile ;
  - `positions.js` enregistre la disposition : le graphe au repos, les positions qui ont bougé ; écritures regroupées et différées (une requête par lot, rien pendant un glisser, envoi immédiat quand la page se ferme), l'une après l'autre ; un échec affiche un message discret et garde les positions pour la fois suivante ;
  - `panel.js` remplit le panneau de la personne sélectionnée (balisage dans le gabarit) : résumé, proches cliquables, portée, « Centrer le réseau ici », « Ouvrir la fiche », « Arbre ».
- **`static/js/carte/`** : la carte des lieux (#18), avec Leaflet sur `GET /api/v1/carte` (et `/api/v1/personnes` pour sa recherche). Rien n'est enregistré.
  - `main.js` lit le point de montage, tient l'état (personne, branche, générations, lieu sélectionné), l'historique et les commandes ;
  - `places.js`, sans dépendance : de la réponse aux lieux, chacun avec ses événements et leurs personnes ;
  - `view.js` dessine avec Leaflet : fond, un marqueur par lieu, regroupement, cadrage, mise en évidence ;
  - `panel.js` liste les événements du lieu sélectionné.
- **`static/js/arbre/`** : l'arbre classique (#16), avec D3 sur `GET /api/v1/arbre/{id}` (et `/api/v1/personnes` pour sa recherche). Rien n'est enregistré : les positions sont calculées à chaque chargement.
  - `main.js` lit le point de montage, tient l'état (personne centrale, générations d'ascendants et de descendants, fratrie, sélection), l'historique et les commandes ;
  - `layout.js`, sans dépendance (ni D3, ni DOM) : la disposition. Une ligne par génération (ascendants au-dessus, descendants au-dessous) ; deux arbres « bien rangés » (à la Reingold-Tilford) qui partagent la personne centrale : l'ascendance, chaque couple de parents centré au-dessus de son enfant (père à gauche, mère à droite), les autres conjoints d'un ascendant à côté de lui, du côté extérieur ; la descendance, chaque personne avec ses conjoints à sa droite et les enfants de chaque union centrés sous le point de l'union. Chaque sous-arbre est rapproché du précédent autant que son contour (l'étendue occupée sur chaque ligne) le permet : aucun croisement, par construction. La fratrie de la personne centrale va sur sa ligne, de part et d'autre, selon la place de l'union dont chacun est issu. **Implexe** : une carte par place ; les proches d'une personne ne sont dessinés qu'à la place la plus proche de la personne centrale (sa génération la plus proche dans le contrat), les autres places sont des renvois ;
  - `view.js` dessine avec D3 les cartes, les points d'union et les traits (filiation adoptive, d'accueil ou autre en tirets, de nature inconnue en pointillés) : zoom, déplacement, info-bulle, sélection (toutes les places d'une personne), vue de départ (tout l'arbre s'il reste lisible, sinon la personne centrale) ;
  - `panel.js` remplit le panneau de la personne sélectionnée : résumé, place dans l'arbre (génération, nature du lien de fratrie, implexe), « Centrer l'arbre ici », « Ouvrir la fiche », « Réseau », « Frise ».

### Le contrat JSON

- **Où** : les schémas sont dans `apps/api/schemas.py`, une classe par objet (`Date`, `Place`, `EventSummary`, `PersonSummary`, `TreePerson`, `Union`, `Filiation`, `Tree`, `Timeline`, `Map`, `Network`…), avec la description de chaque champ et de chaque paramètre (vérifié par un test). La documentation OpenAPI en est tirée : **<http://127.0.0.1:8000/api/v1/docs>** (interactive, servie localement, sans CDN) et `/api/v1/openapi.json`.
- **Graphe normalisé** : des listes à plat de personnes, d'unions et de filiations, reliées par leurs identifiants, plutôt que des objets imbriqués. Une personne atteinte par deux chemins (implexe) n'apparaît qu'une fois.
- **Schémas partagés** : la date (forme française, forme GEDCOM, bornes ISO, clé de tri, qualificatif, précision, indicateur « interprétée »), le lieu, le résumé d'un événement, le résumé d'une personne (naissance ou baptême, décès ou inhumation, en indiquant lequel), l'union, la filiation. Le graphe en réseau (#42), l'arbre (#16), la frise (#17) et la carte (#18, #19) les utilisent ; les schémas propres à chaque point d'accès en **héritent** en ajoutant des champs (`TreePerson`, `TimelinePerson` et `NetworkPerson` étendent `PersonSummary`, `Event` étend `EventSummary`, `TimelineUnion` étend `Union`, `MapPlace` étend `Place`, `MapEvent` étend `Event`) : un champ commun a partout la même forme.
- **Points d'accès** :
  - `GET /api/v1/reseau?personne={id}&degres=2&limite=5000` (`Network`, #43) : le voisinage d'une personne sur 0 à 10 degrés (2 par défaut), ou toute la base sans `personne` (`degres` n'est alors pas permis). Un **degré** est un saut familial d'une personne à un parent (partenaire connu d'une union dont elle est issue, quelle que soit la nature de la filiation), à un enfant ou à un conjoint (autre partenaire d'une de ses unions) : 1 pour les parents, enfants et conjoints, 2 pour les grands-parents, petits-enfants, frères et sœurs (par un parent), beaux-parents… ; des frères et sœurs sans aucun parent connu ne sont pas reliés. Chaque personne a sa distance (`degree`, le plus court chemin ; null pour toute la base), l'indicateur `expandable` (elle a un parent, un enfant ou un conjoint hors du réseau) et sa place enregistrée (`position` : `x`, `y` ; null si elle n'en a pas, #53). Même graphe que l'arbre, mais un lien n'est donné que si ses deux bouts sont dans le réseau : une union, si tous ses partenaires connus y sont ; une filiation, si l'enfant et l'union y sont. Au plus `limite` personnes (5 000 par défaut, 10 000 au plus), les plus proches d'abord (pour toute la base : par id) ; au-delà, `truncated`.
  - `GET /api/v1/arbre/{id}?ascendants=3&descendants=3&fratrie=false` (`Tree`, #13) : l'arbre centré sur une personne, ses ascendants et ses descendants (0 à 10 générations de chaque côté), chacun avec sa génération et l'indicateur d'implexe, avec toutes les unions de la lignée et leurs partenaires, même hors lignée (sans génération). Les enfants d'une union hors du chemin de la lignée n'y sont pas ; `fratrie=true` ajoute les frères et sœurs de la personne centrale, avec leur nature (`sibling` : germain, demi-, adoptif ou incertain) et leurs filiations.
  - `GET /api/v1/frise/{id}?ascendants=0&descendants=3&conjoints=true` (`Timeline`, #14, ascendants #17) : la personne, ses ascendants (0 à 10 générations, aucune par défaut : le paramètre a été ajouté sans rien changer pour les clients de la première version) et sa descendance (0 à 10 générations), chaque personne avec sa génération (même convention que l'arbre), **tous** ses événements en ordre chronologique (puis ceux dont la date est non interprétée ou absente : rien n'est perdu), les unions avec leurs événements, et les filiations qui rattachent chacun à ses parents. Début et fin de vie : les `birth` et `death` du résumé (naissance ou baptême, décès ou inhumation), déduits par le serveur. `span` donne la plus petite et la plus grande borne connue des dates, pour l'axe, et le nombre d'événements sans date utilisable. Les conjoints figurent toujours (les unions les désignent) ; `conjoints=false` omet seulement leurs événements.
  - `GET /api/v1/carte?personne={id}&branche=ascendants|descendants&generations=3&limite=5000` (`Map`, #14) : les lieux localisés (nom complet, niveau, coordonnées et leur origine) et les événements qui s'y rattachent, avec leurs personnes et unions en listes à plat. Sans `personne`, toute la base ; avec elle, les événements de sa lignée (sujet dans la branche, ou union dont un partenaire y est), les deux branches si `branche` est absent. Un événement sans coordonnées est placé sur le lieu englobant le plus proche qui en a (`located_at` ≠ `place`, `approximate`) ; les événements sans lieu localisable sont comptés dans `summary`, pas placés. Au plus `limite` événements (5 000 par défaut, 10 000 au plus), les plus anciens d'abord ; au-delà, `summary.truncated`. Les événements étant en ordre chronologique, le parcours d'une personne (#19) se lit directement : ses événements et ceux de ses unions, dans l'ordre.
  - `PUT /api/v1/reseau/positions` (`PositionsUpdate` → `PositionsSaved`, #53) : enregistre un lot de positions `{person, x, y}` (5 000 au plus, coordonnées de −1 000 000 à 1 000 000, finies), créées ou remplacées en une requête (`INSERT … ON CONFLICT`). Les personnes inconnues sont ignorées (`unknown`). `DELETE /api/v1/reseau/positions` efface toute la disposition (`PositionsDeleted`). Jeton CSRF exigé (403 en JSON sinon) ; nombre de requêtes fixe, quel que soit le nombre de positions.
  - S'y ajoutent le résumé d'une personne (`GET /api/v1/personnes/{id}`, `PersonSummary`) et la recherche par le nom (`GET /api/v1/personnes?q=…&limite=20`, `PersonSearch`, accents et casse ignorés par `Person.objects.search`, comme sur l'accueil), pour choisir la personne de départ.
  - Erreurs, toujours en JSON et en français : 404 pour une personne inconnue, 403 pour une écriture sans jeton CSRF, 422 pour un paramètre invalide (avec le paramètre et le message, `ValidationErrors` ; dans le corps d'une requête, le chemin du champ, par exemple `positions[3].x`).
- **Nombre de requêtes** : borné par génération pour l'arbre et la frise, par degré pour le réseau centré sur une personne (trois par degré, plus sept, dont les positions), fixe pour le réseau entier et pour l'écriture des positions, fixe pour la carte sans filtre (plus une requête par tranche de quatre niveaux de lieux au-delà des quatre premiers) ; jamais proportionnel au nombre de personnes, d'événements ou de lieux. Vérifié par les tests sur deux tailles de données.
- **Générations** relatives à la personne centrale (pour la frise aussi) : 0 pour elle, positives vers les ascendants (+1 parents), négatives vers les descendants (−1 enfants) ; une liste, car un implexe peut placer une personne à plusieurs générations ; vide pour un partenaire hors lignée.
- **Version** : dans l'URL, `/api/v1/`. Ajouter un champ ou une valeur possible reste en version 1 (les affichages ignorent ce qu'ils ne connaissent pas). Retirer, renommer ou changer le sens d'un champ est incompatible : soit on adapte les affichages dans la même PR, soit on ouvre `/api/v2/` à côté de la v1, le temps de les migrer.
- **Tests** : `apps/api/tests/test_contract.py` compare la réponse complète d'un petit réseau, d'un petit arbre, d'une petite frise et d'une petite carte fictifs à une réponse écrite dans le test. Toute modification de forme le fait échouer : on met alors à jour la réponse attendue, la version si besoin, et les affichages.

Ainsi on peut changer le stockage sans toucher aux affichages, ou refaire la frise sans risquer de casser la carte.

## Gabarits et styles

- Gabarit de base : `templates/base.html` ; composants réutilisables : `templates/components/` (paramètres décrits en tête de chaque fichier).
- Couleurs : uniquement dans le bloc `@theme` de `static/src/app.css`. Les gabarits utilisent les classes qui en découlent (`bg-primary`, `text-on-surface`…), jamais de couleur en dur.
- Unités en `rem` / `em` plutôt qu'en `px` (sauf bordures fines).
- Icônes : Material Symbols Rounded, servies localement, via `components/icon.html`.
- Liens externes : nouvel onglet et icône `open_in_new` (gérés par `components/button.html`).

## Tests

- Un dossier `tests/` par application, avec pytest.
- Le domaine se teste sans passer par les vues ; les dates (`dates`) se testent sans base de données. Dans le domaine, seule la saisie (`admin`) se teste par ses pages, pour ce qu'elle ajoute aux modèles : affichage des erreurs, dates en français, recherche, nombre de requêtes. Une règle déjà vérifiée sur le modèle n'y est pas retestée.
- Les modules en Python pur de l'import et du géocodage (`reader`, `convert`, `report`, `http`, `providers`) se testent sans base de données ; l'import complet, sur un petit fichier fictif (`apps/gedcom/tests/data/exemple.ged`) ; le géocodage, sans réseau (voir « Ce qui sort »).
- L'API se teste par ses points d'accès (`apps/api/tests/`), pour ce qu'elle ajoute aux services : forme des réponses, passage des paramètres, erreurs, nombre de requêtes (voir [Le contrat JSON](#le-contrat-json)). Les règles de parenté, de voisinage du réseau, de tri des événements et de repli sur les lieux englobants se testent sur les services, la recherche sans accents sur les modèles (`apps/genealogy/tests/`).
- La disposition des affichages se teste sur ses services (`apps/layouts/tests/`) : création et remplacement, personnes inconnues, bornes, cascade, nombre de requêtes sur plusieurs tailles ; l'API, pour ce qu'elle y ajoute (forme, 422 en français, CSRF exigé).
- **`static/js/frise/`** : la frise verticale (#17), le temps de haut en bas, avec D3 sur `GET /api/v1/frise/{id}` (et `/api/v1/personnes` pour sa recherche). Rien n'est enregistré.
  - `main.js` lit le point de montage, tient l'état (personne centrale, générations d'ascendants et de descendants, conjoints, sélection), l'historique et les commandes ;
  - `life.js`, sans dépendance : des dates du contrat (bornes, `interpreted`) à la barre de vie, c'est-à-dire un intervalle d'incertitude à chaque extrémité (net, estompé, ouvert, absent). Sans décès ni inhumation connu, la personne est considérée comme en vie (barre pleine jusqu'à aujourd'hui) ; un décès connu sans date n'invente pas de fin. Repère déduit des proches pour une personne sans date ;
  - `layout.js`, sans D3 ni DOM : une colonne par barre. Les ascendants sont à gauche de la personne centrale (ses parents dans les deux colonnes qui la précèdent, leurs parents avant eux), la descendance à sa droite (personne, conjoints, puis enfants du plus jeune au plus âgé avec leur descendance) ; traits des filiations et des unions, renvois de l'implexe ;
  - `view.js` dessine avec D3 : axe des années, zoom **vertical** (les colonnes et le texte gardent leur taille), déplacement, noms qui suivent la période visible, info-bulle, sélection ;
  - `notes.js` dit en mots ce qui manque aux dates ; `panel.js` remplit le panneau de la personne.
- Les pages se testent par leurs vues (`apps/core/tests/`), pour ce qu'elles ajoutent aux services : recherche (avec et sans accents, sans résultat, limite), fiche complète, 404, nombre de requêtes sur deux tailles de données ; pour les pages des affichages, le point de montage et ses attributs `data-*`, le passage des paramètres et la 404 (le dessin lui-même, en JavaScript, se vérifie à l'écran). La normalisation et la fiche elle-même se testent sur le domaine (`test_search.py`, `test_profile.py`).
- Le HTML des pages principales est validé par le Nu Html Checker du W3C, **en local** (`apps/core/tests/test_html_validation.py`, validateur installé par `python manage.py install_validator` ; voir le README). Erreurs et avertissements font échouer le test ; il est ignoré si le validateur est absent, sauf en CI (`REQUIRE_HTML_VALIDATOR=1`). Chaque nouvelle page s'ajoute à la liste `PAGES` du test, dans la PR qui la crée ; la clôture d'un milestone qui touche au HTML vérifie que cette liste couvre bien ses pages. `PAGES` couvre aussi les états notables d'une page (recherche avec et sans résultat, ou limitée ; fiche avec et sans proches ; réseau entier, centré, sans dates ; arbre et frise sans personne, centrés, sans dates ; 404). La documentation interactive de l'API (`/api/v1/docs`) n'y est pas : c'est la page Swagger UI fournie par django-ninja, dont le balisage n'est pas à nous. Les pages de l'administration de Django n'y sont pas : le validateur n'y relève que des défauts du balisage propre à Django (tableaux de la barre latérale, option vide des listes à autocomplétion), que le projet ne maîtrise pas. Une page de l'administration qui contient un gabarit à nous est validée à part, en écartant ces seuls messages connus (`DJANGO_ADMIN_MESSAGES`) : c'est le cas de la fiche d'un lieu et de son bouton « Géocoder » (#12).

## Vérification

Les règles de dépendances entre applications Python sont écrites dans `pyproject.toml` (section `[tool.importlinter]`) et vérifiées par [import-linter](https://import-linter.readthedocs.io/) :

```bash
lint-imports
```

La CI lance cette commande à chaque PR. Contrats actuels :

1. **Couches** : `apps.genealogy` en bas, `apps.documents` et `apps.layouts` au-dessus (indépendantes entre elles), puis `apps.core`, `apps.api`, `apps.gedcom` et `apps.geocoding`, indépendantes entre elles. Une application encore inexistante (`apps.documents`) est notée entre parenthèses dans `pyproject.toml` : la règle s'appliquera dès sa création.
2. **Configuration** : aucune application n'importe `config`.
3. **Dates en Python pur** : `apps.genealogy.dates` n'importe pas Django (#5).
4. **Niveaux internes du domaine** : `admin` au-dessus de `services`, au-dessus de `models`, au-dessus de `fields`, au-dessus de `dates` ; un niveau n'importe jamais un niveau supérieur (#10). `admin` y figure (#9) pour garantir que rien, dans le domaine, ne dépend de l'interface de saisie.
5. **Import GEDCOM en Python pur** : `apps.gedcom.reader`, `convert` et `report` n'importent ni Django ni le domaine (#11).
6. **Niveaux internes de l'import** : `management` au-dessus d'`importer`, au-dessus de `reader`, `convert` et `report`, indépendants entre eux (#11).
7. **Géocodage en Python pur** : `apps.geocoding.http` et `providers` n'importent ni Django ni le domaine (#12).
8. **Niveaux internes du géocodage** : `admin` et `management` au-dessus de `geocoder`, au-dessus de `models` et `providers`, au-dessus de `http` ; deux modules d'un même niveau sont indépendants entre eux (#12).
9. **Contrat de l'API sans le domaine** : `apps.api.schemas` n'importe ni `apps.genealogy` (#13) ni `apps.layouts` (#53). Le contrat ne bouge pas quand le domaine change ; seule la conversion (`serializers`) s'adapte. Les bornes communes (taille d'un lot de positions, coordonnée la plus grande) y sont recopiées, et un test vérifie qu'elles restent égales.
10. **Niveaux internes des dispositions** : `services` au-dessus de `models` (#53).
11. **Niveaux internes de l'API** : `api` au-dessus de `serializers`, au-dessus de `schemas` (#13).

Les modules JavaScript des affichages ont leur propre vérification, un test pytest (`apps/core/tests/test_js_architecture.py`, lancé avec les autres) qui lit les `import` de chaque fichier de `static/js/` :

- un affichage (`static/js/<affichage>/`) n'importe que ses propres fichiers, `shared/` et `static/vendor/` ;
- `shared/` n'importe que `shared/` et `static/vendor/` ;
- tout import est relatif et mène à un fichier existant : ni paquet npm (pas de construction), ni URL (pas de CDN).

Le même fichier vérifie que la copie locale de D3 n'a pas changé depuis sa vérification (`static/vendor/d3/SHA256SUMS`).

## Ajouter une application

1. La créer dans `apps/` (`python manage.py startapp <nom> apps/<nom>`, puis `name = "apps.<nom>"` dans son `apps.py`, identifiants en anglais) et l'ajouter à `INSTALLED_APPS` (`config/settings.py`).
2. Décider de sa place dans les couches et l'ajouter au contrat dans `pyproject.toml`. Ce qui ne relève pas de la généalogie (un état d'affichage, par exemple) ne va pas dans le domaine : c'est une extension (comme `apps.layouts`, #53), au-dessus de lui et sous les applications qui l'utilisent. Si elle a plusieurs niveaux internes, un contrat de plus les décrit.
3. Mettre à jour ce document.
