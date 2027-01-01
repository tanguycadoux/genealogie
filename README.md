# Généalogie

Outil personnel pour représenter un arbre généalogique : graphe en réseau, arbre classique, frise verticale descendante et carte. Les scans et les PDF (actes, photos…) s'y rattachent comme preuves, et chaque affichage dit le lien de parenté entre deux personnes.

## Installation

L'application fonctionne sous Linux et sous Windows. Prérequis : Python 3.12 ou plus récent (sous Windows, celui de [python.org](https://www.python.org/downloads/windows/)) et Git.

Sous Linux :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Sous Windows, dans PowerShell :

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Si PowerShell refuse d'exécuter `Activate.ps1`, lancer d'abord `Set-ExecutionPolicy -Scope Process RemoteSigned` (valable pour cette fenêtre seulement), ou utiliser l'invite de commandes avec `.venv\Scripts\activate.bat`.

Une fois l'environnement virtuel activé, **toutes les commandes `python …` de ce document sont les mêmes sous Linux et sous Windows**.

Dans `.env`, remplacer `SECRET_KEY` par une clé générée avec :

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Puis créer la base et un compte administrateur :

```bash
python manage.py migrate
python manage.py createsuperuser
```

La base (`db.sqlite3`), les documents (dossier `media/`, ou celui de `MEDIA_ROOT` dans `.env`) et `.env` ne sont pas dans le dépôt : chaque machine a les siens. Pour retrouver les mêmes données sur une autre machine, arrêter l'application puis y copier `db.sqlite3` **et le dossier des documents** ; les fichiers sont les mêmes sous Linux et sous Windows, mais les modifications faites ensuite de chaque côté ne se synchronisent pas.

## Lancement

Compiler d'abord la feuille de styles (voir [Styles et icônes](#styles-et-icônes)), puis :

```bash
python manage.py runserver
```

L'application est sur <http://127.0.0.1:8000/>, l'administration sur <http://127.0.0.1:8000/admin/>.

Si les pages s'affichent sans styles ni icônes (erreurs 404 sur `/static/…` dans la console du navigateur), vérifier que `.env` contient `DEBUG=True`, sans commentaire à la suite sur la ligne : sans lui, Django ne sert pas les fichiers statiques. Relancer ensuite `runserver`, qui ne relit pas `.env` tout seul. Une variable d'environnement `DEBUG` déjà définie sur la machine passe avant `.env`.

L'accueil cherche une personne par son nom ou ses prénoms, sans tenir compte des accents ni des majuscules (« eloise le goel » trouve Éloïse LE GOËL) ; chaque mot doit être trouvé. Chaque résultat mène à la **fiche** de la personne (`/personnes/<id>/`) : identité, événements dans l'ordre chronologique avec leurs dates et lieux, parents, unions avec leurs enfants, frères et sœurs, sources ; chaque personne citée mène à sa propre fiche, et le bouton « Modifier » ouvre sa saisie dans l'administration.

### Tableau des personnes

Le lien « Personnes » de l'en-tête (`/personnes/`) liste toute la base, une ligne par personne : naissance et décès (date et lieu), ce qui les prouve et le nombre de documents rattachés, chaque personne menant à sa fiche. **Ce qui manque est écrit en rouge.**

- Une preuve est un **document** (scan ou PDF, ouvert à la bonne page), ou une **source sans fichier** (venue d'un import, par exemple), avec sa localisation et sa confiance.
- Faute de naissance, le baptême est montré (« bapt. ») ; faute de décès, l'inhumation (« inh. »).
- Une personne née il y a moins de 100 ans, sans décès connu, est notée « en vie ? » : ce n'est pas un manque.
- Chaque en-tête trie la colonne (les valeurs absentes en dernier). On filtre par le nom, par « Date ou lieu manquant » et par « Sans preuve » (ni document ni source).
- Le bouton à côté de chaque en-tête **filtre la colonne** : sexe ; dates « du … au … » (les dates qui peuvent tomber dans la période, « v. 1850 » compris) ou « exactement le » (les dates sans approximation), en année, mois ou jour ; lieu, lieux englobants compris ; renseignements manquants ou imprécis ; type de preuve et confiance ; avec ou sans document. Les filtres se cumulent, restent dans l'adresse de la page, et « Effacer les filtres » les retire tous.

### Boîte principale

En haut à gauche du réseau, de l'arbre, de l'éventail, de la frise et des deux cartes, la même boîte. Son titre est le **nom de la personne choisie**, suivi d'une **croix** qui la retire : la vue repart vierge (réseau entier, tous les lieux, ou arbre et frise à choisir) et la **recherche** « Rechercher » apparaît ; « Précédent » retrouve la personne. Dessous : les réglages de l'affichage, puis le décompte, le bouton « Légende » (réseau, arbre, éventail, frise) et le **(?)** de l'aide, qui ouvrent leur bulle au survol ou au focus. Sur un petit écran (téléphone, debout ou couché), la boîte est repliée en un bouton loupe.

### Vue d'ensemble et zoom

En bas à gauche des mêmes affichages, le même bloc : **tout le dessin en petit**, le cadre de la partie visible (cliquer ou glisser pour s'y déplacer) et les boutons « Dézoomer », « Zoomer », « Tout voir » et « Replier ». Au clavier, la vue d'ensemble se déplace avec les flèches et zoome avec `+` et `-`. Sur un petit écran elle est repliée : les boutons seuls. « Tout voir » évite de placer le dessin sous le bloc (sauf si la place à côté est trop petite), et une personne choisie n'y reste pas cachée. Sur la frise, colonnes et années y ont chacune leur échelle ; sur les cartes, elle montre les lieux (et les trajets), sans charger de tuiles.

### Graphe en réseau

Le bouton « Réseau » de la fiche (ou le lien « Réseau » de l'en-tête, pour le réseau entier) montre la famille sous forme de graphe de forces. **L'année en cours est au centre**, et chaque personne en est d'autant plus loin qu'elle est née il y a longtemps, avec un cercle de repère tous les 50 ans (l'arbre par générations est à part, voir [Arbre](#arbre)) : chaque personne est un nœud (carré pour un homme, rond pour une femme, losange pour un sexe inconnu), chaque couple un petit point relié aux deux partenaires et à leurs enfants (en pointillés : filiation adoptive, d'accueil ou de nature inconnue). La personne centrale est entourée d'un halo ; un anneau en pointillés signale une personne qui a d'autres proches hors du graphe.

- `/reseau/<id>/` : le graphe centré sur une personne, à tous les degrés connus par défaut (un degré : un saut vers un parent, un enfant ou un conjoint) ; le curseur « Degrés » en réduit le nombre, de 1 au plus lointain connu (`?degres=N` dans l'adresse), son dernier cran valant « tous ». `/reseau/` : le réseau entier.
- **Cliquer sur une personne** (ou Entrée au clavier) ouvre son **panneau** (à droite, ou en bas sur un téléphone) : sexe, naissance et décès, parents, conjoints, enfants, frères et sœurs présents dans le graphe (chacun cliquable), et les boutons « Centrer le réseau ici », « Ouvrir la fiche » et « Lien de parenté ». Son **réseau proche** est mis en évidence, le reste atténué ; le curseur « Proches mis en évidence » règle la portée : 1 pour ses parents, frères et sœurs, conjoints et enfants, chaque cran ajoutant les mêmes proches de chacun d'eux (jusqu'à 4). Échap, « Fermer » ou un clic sur le fond ferment le panneau, et le lien de parenté avec lui.
- **Double-cliquer** sur une personne (ou « Centrer le réseau ici ») recentre le graphe sur elle. La croix à côté du nom revient au réseau entier, où la recherche (accents ignorés) choisit une autre personne. L'adresse suit (`?selection=` pour la personne sélectionnée) : les boutons précédent et suivant du navigateur fonctionnent, et le lien se partage.
- Survoler une personne (ou lui donner le focus au clavier) montre son nom, ses dates et lieux de naissance et de décès. Molette ou pincement pour zoomer, glisser le fond pour se déplacer ; « Tout voir » ajuste le zoom.
- **Distance au centre** : elle suit l'année de naissance (à défaut, de baptême), à quelques années près, car les personnes s'écartent pour ne pas se chevaucher ; la date exacte est dans l'info-bulle. Une naissance inconnue est estimée d'après les proches (une génération de 30 ans), sinon d'après le décès ; une personne sans aucun repère est au-delà des autres.
- **Glisser une personne** réorganise le graphe : ses proches suivent. Relâchée, elle reste soumise aux forces comme les autres et retrouve sa place parmi ses proches, vers le cercle de son année.
- **La disposition est enregistrée** en base : un seul plan pour tous les réseaux, quelle que soit la personne centrale, réseau entier compris. Au chargement suivant, au recentrage ou en revenant en arrière, chacun repart de sa place ; les nouveaux venus se placent près de leurs proches, sur leur cercle. L'enregistrement se fait une fois le graphe au repos. « Réinitialiser la disposition » (avec confirmation) efface tout et repart des années de naissance. Si l'enregistrement échoue (serveur arrêté…), un message discret le dit, et le graphe reste utilisable.
- Avec le réglage système « réduire les animations », le graphe s'affiche directement à sa place, sans animation.
- **Lien de parenté** : le bouton du même nom (ou du panneau d'une personne) ouvre l'outil. On choisit deux personnes, par la recherche, par le bouton en forme de viseur puis un clic sur le graphe, ou directement par Ctrl+clic (Cmd sur Mac) sur chacune (l'outil ouvert, un clic recommence avec la personne cliquée en premier, un Ctrl+clic change la seconde) ; il dit leur lien (« Marie est la grand-tante de Paul ») dans le panneau de la première, avec à côté de la phrase de quoi changer ou retirer la seconde, « Inverser » le dit dans l'autre sens, et le chemin est coloré sur le graphe, les personnes manquantes ajoutées sans que la disposition enregistrée change. Les deux personnes sont dans l'adresse (`?de=`, `?a=`).

Le graphe est dessiné en JavaScript (sans JavaScript, la page renvoie à la recherche et aux fiches) avec [D3.js](https://d3js.org/), servi localement (voir [D3.js](#d3js)).

### Arbre

Le bouton « Arbre » de la fiche (ou le menu « Arbre » de l'en-tête, qui propose ses vues, « Arbre classique » et « Éventail », et demande de choisir une personne) montre l'**arbre classique** : la personne centrale au milieu, ses ascendants au-dessus et ses descendants au-dessous, une génération par ligne. Les positions sont calculées (rien à glisser, rien d'enregistré) et les traits ne se croisent pas.

- `/arbre/<id>/` : l'arbre centré sur une personne, avec tous ses ascendants et descendants connus par défaut ; les curseurs « Ascendants » et « Descendants » en réduisent le nombre, de 0 à la dernière génération connue (`?ascendants=N&descendants=N`), leur dernier cran valant « tous », la case « Frères et sœurs » montre la fratrie de la personne centrale (cochée par défaut ; `?fratrie=non` pour la cacher). `/arbre/` : choisir une personne par la recherche.
- Chaque personne est une carte (prénoms, nom, années de vie ; un carré pour un homme, un rond pour une femme, un losange pour un sexe inconnu). Un **point entre deux conjoints** marque leur union ; leurs enfants en partent. Un ascendant remarié a son autre conjoint à côté de lui, du côté extérieur ; une personne de la descendance a tous ses conjoints à sa droite, chaque union avec ses enfants : les demi-frères et sœurs sont rattachés à la bonne union. Quand un autre conjoint s'intercale, le trait de l'union passe au-dessus des cartes, avec son point. Un parent seul (l'autre inconnu) : les enfants partent de sa carte.
- La **fratrie** est sur la ligne de la personne centrale, chacun relié à l'union dont il est issu : germains à gauche, demi-frères et sœurs du côté du parent commun, adoptifs et liens incertains reconnaissables à leur trait (tirets : filiation adoptive, d'accueil ou autre ; pointillés : filiation de nature inconnue).
- **Implexe** : une personne atteinte par plusieurs chemins (cousins mariés…) a une carte à chacune de ses places, avec une pastille « ×2 » (le nombre de places). Ses ascendants (ou descendants) ne sont dessinés qu'une fois, à la place la plus proche de la personne centrale ; ses autres cartes, à bord en tirets, sont des renvois. La sélectionner encadre toutes ses places.
- **Cliquer sur une personne** (ou Entrée au clavier) ouvre son panneau : sexe, naissance et décès, place dans l'arbre, et les boutons « Centrer l'arbre ici », « Ouvrir la fiche », « Réseau » et « Frise ». **Double-cliquer** recentre l'arbre sur elle. L'adresse suit (`/arbre/<id>/`, `?selection=`) : précédent et suivant du navigateur fonctionnent.
- Survoler une personne montre ses dates et lieux ; molette ou pincement pour zoomer, glisser le fond pour se déplacer ; « Personne centrale » et « Tout voir » recentrent la vue. Un grand arbre s'ouvre sur la personne centrale, un petit en entier.
- La légende des deux vues est sous le bouton « Légende », leur aide sous **(?)**, montrées au survol ou au focus.
- **Éventail des ancêtres** (menu « Arbre » de l'en-tête › « Éventail », `?vue=eventail`) : la personne centrale au milieu d'un cercle complet, côté du père à gauche et côté de la mère à droite. Le bouton « Rayon » choisit un anneau par **génération** (par défaut) ou un rayon selon l'année de **naissance** (`?rayon=naissance`) : le bord extérieur d'une personne est à son année de naissance, avec un cercle de repère tous les 50 ans ; une naissance inconnue est estimée comme sur le réseau (l'info-bulle le dit), et un secteur garde une épaisseur minimale quand les deux naissances sont très proches. **Tous les ancêtres connus** sont montrés ; le curseur « Générations » en limite le nombre (`?generations=N`). Un parent inconnu d'une personne connue est une case en pointillés, pour voir d'un coup d'œil ce qui reste à trouver. Chaque personne n'a que deux places de parents : la filiation biologique d'abord, un « + » signalant d'autres parents (adoption…), nommés dans le panneau. Implexe, clic, double-clic, info-bulle, zoom et lien de parenté fonctionnent comme dans l'arbre ; les noms des anneaux lointains se lisent en zoomant. Changer de vue garde la personne centrale, la sélection et le lien de parenté. Ni descendants ni frères et sœurs.
- **Lien de parenté** : le même outil que sur le [réseau](#graphe-en-réseau) (bouton des commandes ou du panneau, Ctrl+clic sur deux personnes, clic sur le fond pour tout fermer), dans le panneau de la première personne. Le chemin est coloré sur les cartes et les traits de l'arbre, le reste atténué. Quand il sort de l'arbre affiché (cousins, alliances), personne n'y est ajouté : le panneau nomme les absents, déplie le chemin complet et propose de l'ouvrir sur le réseau.

### Frise

Le bouton « Frise » de la fiche (ou du panneau de l'arbre, ou le lien « Frise » de l'en-tête) montre la **frise verticale** d'une personne : le temps s'écoule de haut en bas, ses ascendants sont au-dessus (ils sont nés avant), ses descendants au-dessous, et chaque personne a une **barre de vie** reliée à ses parents. Rien n'est enregistré.

- `/frise/<id>/` : la frise centrée sur une personne, avec tous ses ascendants et descendants connus par défaut ; les curseurs « Ascendants » et « Descendants » en réduisent le nombre, de 0 à la dernière génération connue (`?ascendants=N&descendants=N`), leur dernier cran valant « tous », la case « Conjoints » donne ou non une barre aux conjoints des descendants (cochée par défaut ; `?conjoints=non`). `/frise/` : choisir la personne par la recherche.
- **Disposition** : une colonne par personne. Les parents de la personne centrale sont dans les deux colonnes qui la précèdent, leurs propres parents juste avant eux, côté du père puis côté de la mère ; les descendants sont à sa droite (conjoints à côté d'eux). Un grand arbre s'ouvre sur la personne centrale, un petit en entier.
- Chaque barre va de la naissance au décès (à défaut, du baptême à l'inhumation, signalés « b. » et « inh. »). Un **dégradé** marque une date approchée (« vers », « entre », année seule : l'étendue possible) ; des **bords en tirets**, une date « avant » ou « après » ; des **pointillés**, une extrémité inconnue ou non interprétée. Une personne **sans décès ni inhumation connu est considérée comme en vie** : sa barre est pleine jusqu'à aujourd'hui, quelle que soit sa naissance ; un décès connu mais sans date est signalé par des pointillés et « †? ». Une personne **sans aucune date** a une barre vide en pointillés, placée d'après ses proches et signalée au-dessus de la frise ; sans décès connu, elle va jusqu'à aujourd'hui, et aucune barre ne dépasse la date du jour.
- Un trait part d'un parent à la naissance de chaque enfant, avec un point sur la barre de l'autre parent ; les enfants sont rangés **du plus jeune au plus âgé**, de gauche à droite, pour que ces traits ne traversent pas les barres de leurs frères et sœurs. Un losange marque la date d'un mariage. Implexe : une barre à chaque place (les renvois estompés, « ×2 »), les proches dessinés une seule fois.
- **Zoom sur le temps** : molette, pincement, les boutons de la [vue d'ensemble](#vue-densemble-et-zoom), ou une période précise (« De l'année … à l'année … »). Glisser pour se déplacer (Maj + molette : de côté ; au clavier : flèches, `+` et `-`). Le nom reste visible quand le haut d'une barre sort de l'écran. « Personne centrale » revient à la vue de départ, « Tout voir » resserre aussi les colonnes. On ne peut pas faire défiler la frise avant sa première barre ni après aujourd'hui. La page tient dans la hauteur de la fenêtre ; la [boîte principale](#boîte-principale) est en haut à gauche.
- **Cliquer sur une personne** (ou Entrée) ouvre son panneau : ses événements et mariages, sa génération, ce que ses dates ont d'incertain, et les boutons « Centrer la frise ici », « Ouvrir la fiche », « Arbre » et « Réseau ». **Double-cliquer** centre la frise sur elle.
- **Lien de parenté** : le même outil que sur le [réseau](#graphe-en-réseau) (bouton « Lien de parenté » de la page ou du panneau, ou Ctrl+clic, Cmd sur Mac, sur deux personnes). Les barres et les traits du chemin sont mis en évidence, le reste atténué, et la frise se cadre dessus. Personne n'est ajouté à la frise : si le chemin en sort, le panneau dit qui n'y est pas, donne la chaîne complète (« Voir le chemin ») et propose « Voir sur le réseau ». Les deux personnes sont dans l'adresse (`?de=`, `?a=`).

### Carte

Le bouton « Carte » de la fiche (la lignée de la personne), ou le menu « Cartes » › « Lieux » de l'en-tête (tous les lieux), place les événements sur un fond [OpenStreetMap](https://www.openstreetmap.org/).

- `/carte/` : tous les lieux. `/carte/<id>/` : la lignée d'une personne ; les réglages « Branche » (les deux, ascendants ou descendants) et « Générations » (de 0 à la dernière génération connue, toutes par défaut, le dernier cran valant « toutes ») sont dans l'adresse (`?branche=descendants&generations=2`). La croix à côté du nom revient à la carte entière, où la recherche choisit la personne.
- Un marqueur par lieu, avec son nombre d'événements ; les marqueurs proches sont regroupés. **Cliquer sur un marqueur** (ou Entrée au clavier) liste ses événements, dans l'ordre chronologique, avec leurs personnes (lien vers la fiche, et vers la carte de leur lignée).
- **Lien de parenté** : le bouton du même nom, ou l'icône de chemin à côté d'un nom dans le panneau d'un lieu (Ctrl+clic, Cmd sur Mac, pour la seconde personne), ouvre l'outil dans ce panneau, sous le lieu. Un lien trouvé, la carte ne montre plus que les lieux des personnes du chemin (les leurs et ceux de leurs unions, quelle que soit la lignée affichée) ; un nom du chemin cadre la carte sur ses lieux. Échap, « Fermer » ou un clic sur le fond ferment tout et rendent la carte d'avant. Les deux personnes sont dans l'adresse (`?de=`, `?a=`).
- Seuls les lieux qui ont des coordonnées sont placés (voir [Géocodage](#géocodage)). Un lieu sans coordonnées se rabat sur le lieu englobant qui en a : son marqueur est clair, à bord en tirets. Le décompte de la boîte principale signale les événements absents de la carte.
- Le fond de carte est la **seule chose chargée depuis Internet** : les serveurs d'OpenStreetMap reçoivent l'adresse IP et les zones regardées, jamais de nom ni de date. Hors ligne, les marqueurs s'affichent sans fond.

### Migrations

Le menu « Cartes » › « Migrations » de l'en-tête montre les **déplacements** de la famille et sa répartition dans le temps.

- `/carte/migrations/` : toute la famille. `/carte/migrations/<id>/` : la lignée d'une personne, avec les mêmes réglages que la carte des lieux ; « Générations » à 0 pour suivre la personne (et, pour ses unions, ses conjoints).
- Chaque flèche relie deux lieux successifs d'une personne, d'après ses événements datés et localisés (naissance, mariage, résidences, décès… ; l'inhumation n'est pas un déplacement). Elle est plus épaisse quand les déplacements sont nombreux ; la survoler dit qui et quand. Les trajets de la personne choisie ont leur couleur.
- **Liens parents → enfants**, en tirets : du dernier lieu connu de chaque parent au lieu de naissance (ou de baptême) de l'enfant, quand il diffère (si la naissance n'est pas datée, le lien part du dernier lieu connu du parent de son vivant, à titre indicatif) ; les filiations adoptives et d'accueil n'en ont pas. La case « Liens parents → enfants » de la boîte principale les masque (`?filiations=non`).
- **Curseur « Année »** (`?annee=1930`) : chaque marqueur compte les personnes en vie qui se trouvent alors dans ce lieu (le dernier connu), et les déplacements des dix années précédentes sont mis en évidence. Sans décès connu, une personne est montrée jusqu'à ses 100 ans. « Toute la période » revient à l'ensemble des trajets.
- Cliquer sur un marqueur liste les événements et les personnes du lieu. Sur toute la période, toute personne qui a un lieu connu est montrée, même sans date : une naissance non datée commence son parcours, un décès non daté le termine. Avec une année, il faut au moins une date (sinon la personne est comptée à part). Une personne dont aucun lieu n'a de coordonnées n'apparaît pas (voir [Géocodage](#géocodage)).

Les données s'importent d'un fichier GEDCOM (voir [Import d'un fichier GEDCOM](#import-dun-fichier-gedcom)) ou se saisissent dans l'administration, avec le compte créé par `createsuperuser` : personnes, unions (partenaires et enfants), événements, lieux, sources et citations, et les documents (voir [Documents](#documents)). Les dates s'écrivent en français, y compris incertaines : « 12/03/1901 », « mars 1901 », « v. 1850 », « avant 1900 », « entre 1820 et 1825 », « 1900-1909 » (pour « de 1900 à 1909 »)…

La fiche montre les **documents** d'une personne (vignette, titre, date, rôle). La page d'un document (`/documents/<id>/`) l'affiche (PDF intégré ; image à zoomer par les boutons, Ctrl + molette ou deux doigts), avec sa transcription, les personnes liées et ce qu'il prouve ; une source de la fiche qui a un document y mène, et pour un PDF l'ouvre à la bonne page.

Chaque document a une vignette (l'image réduite, ou la première page du PDF), créée à son enregistrement. `python manage.py generate_thumbnails` crée celles qui manquent (documents ajoutés avant les vignettes, dossier copié sans elles) ; avec `--refresh`, il les refait toutes. Un fichier illisible montre une image de remplacement.

Après une mise à jour du dépôt (`git pull`, changement de branche), relancer `pip install -r requirements-dev.txt` (qui comprend `requirements.txt` ; sans les outils de développement : `pip install -r requirements.txt`), car les dépendances changent (django-ninja depuis M4), puis `python manage.py migrate` (qui remplit par exemple le nom de recherche des personnes déjà en base, M5, ou crée la table de la disposition du graphe en réseau, #53) et `python scripts/tailwind.py build`.

## Documents

Dans l'administration, « Documents » ajoute un scan ou une photo (PDF, JPEG, PNG ou WebP, 50 Mo au plus) : de préférence le PDF complet plutôt qu'une capture d'une page. Pour un acte photographié en plusieurs images (recto et verso, deux pages d'un registre), les choisir ensemble (Ctrl + clic) : elles sont réunies sans perte en un PDF d'une page par image, dans l'ordre des noms de fichiers (`page2` avant `page10`), 50 Mo au plus en tout. Sur la page d'un document :

- **Où trouver l'original** : le dépôt, la cote et le lien se saisissent sur le document. La source correspondante est créée et tenue à jour d'elle-même ; « Rattacher à une source existante » ne sert que si plusieurs fichiers viennent du même registre, ou si l'acte est déjà cité par un import.
- **Personnes** : toutes celles qui y figurent, chacune avec son rôle.
- **Preuves** : « Ajouter des preuves » (où mène aussi l'enregistrement d'un nouveau document qui a des personnes) propose les événements de ces personnes et de leurs unions à cocher, avec la page pour un PDF, et de créer ceux qui manquent, avec leur précision (un métier, par exemple). La confiance se choisit ligne par ligne. La source et la citation sont créées d'elles-mêmes. Si un événement a déjà une source sans fichier (import GEDCOM, par exemple), la page demande si c'est le même acte : si oui, le fichier s'y rattache ; sinon, une deuxième preuve s'ajoute.
- **Citations saisies ailleurs** : une citation de la même source ajoutée sur un événement ou une union n'est pas reliée au fichier. La page du document la signale et permet de la relier.
- **Doublons de sources** : dans « Sources », l'action « Fusionner les sources sélectionnées » réunit celles qui désignent le même acte.
- **Illustration** : « événements illustrés » et « unions illustrées » relient sans rien prouver (une photo de mariage).
- Les participants des événements (témoins, parrain…) sont proposés par un bouton.

Les pages d'une personne et d'un événement listent leurs documents.

## Import d'un fichier GEDCOM

Un arbre exporté d'un logiciel de généalogie (GEDCOM 5.5.1, en UTF-8, avec ou sans BOM) s'importe dans une base **vide** :

```bash
python manage.py migrate
python manage.py import_gedcom ~/chemin/vers/arbre.ged --dry-run   # simulation : rapport, rien d'enregistré
python manage.py import_gedcom ~/chemin/vers/arbre.ged             # import réel
```

Sous Windows, donner le chemin complet entre guillemets, par exemple `"C:\Users\nom\Documents\arbre.ged"`.

L'import crée personnes, unions, filiations, événements, lieux (avec leurs coordonnées), sources et citations, en une seule transaction : en cas d'erreur, rien n'est enregistré. Il affiche un rapport : nombres d'éléments créés, éléments ignorés (médias `OBJE`, repris par #20 ; codes postaux des lieux ; le code INSEE, lui, est conservé sur la commune), puis les avertissements par catégorie avec quelques exemples localisés par numéro de ligne et identifiant (`--exemples N` pour en voir plus). Le rapport ne cite jamais le contenu du fichier.

- Les dates qui ne se lisent pas (calendrier julien ou républicain, texte libre…) sont conservées telles quelles et signalées.
- Une base qui contient déjà des personnes est refusée, pour ne pas tout dupliquer en relançant l'import. `--force` ajoute quand même le fichier aux données existantes, sans rien supprimer ni fusionner (les lieux de même nom au même endroit sont réutilisés) ; un fichier déjà importé (mêmes identifiants GEDCOM) reste refusé.
- Pour repartir de zéro : supprimer `db.sqlite3`, puis `python manage.py migrate` et `createsuperuser`.

**Le fichier `.ged` contient des données familiales : ne jamais le placer dans le dépôt.** Le garder hors du dossier du projet ; `.gitignore` écarte de toute façon les fichiers `*.ged`, sauf le fichier fictif des tests (`apps/gedcom/tests/data/exemple.ged`).

## Géocodage

Une fois l'arbre importé (l'import remplit les codes INSEE des communes), les lieux sans coordonnées peuvent être placés sur la carte par géocodage, **à la demande** :

```bash
python manage.py geocode_places --dry-run --limit 10   # essai : rien n'est enregistré
python manage.py geocode_places                        # lieux sans coordonnées
```

- Une commune qui a un code INSEE (rempli par l'import GEDCOM) est cherchée par l'[API Découpage administratif](https://geo.api.gouv.fr/decoupage-administratif) (geo.api.gouv.fr, service public gratuit) : on obtient le centre de la commune, sans ambiguïté. Une commune disparue (fusionnée depuis) n'y figure plus : on passe alors à Nominatim.
- Les autres lieux sont cherchés par [Nominatim](https://nominatim.org/) (OpenStreetMap), avec leur nom complet (« Brest, Finistère, Bretagne, France »).
- Seuls des noms de lieux et des codes INSEE sont envoyés, au plus une requête par seconde par service. Les réponses, « rien trouvé » compris, sont gardées en cache : une requête n'est jamais posée deux fois.
- Une coordonnée saisie à la main ou importée n'est **jamais** remplacée ; une coordonnée géocodée peut toujours être corrigée à la main (choisir alors « Saisie à la main » comme origine).
- Options : `--limit N` (au plus N lieux), `--niveau municipality` (un niveau seulement : `country`, `region`, `department`, `municipality`, `locality`, `other` ; option répétable), `--refresh` (géocoder à nouveau les lieux déjà géocodés), `--no-cache` (ignorer le cache), `--purge-cache` (le vider), `--dry-run` (rien n'est enregistré sur les lieux ; le cache, lui, est rempli).
- La commande affiche chaque lieu traité et un résumé (trouvés, introuvables, ignorés, erreurs, réponses depuis le cache). Une erreur passagère est comptée et le traitement continue ; il s'arrête après 5 erreurs d'affilée, ou dès que le service refuse les requêtes (trop de requêtes) : réessayer plus tard.

Dans l'administration, la liste des lieux propose l'action « Géocoder les lieux sélectionnés » (20 lieux au plus à la fois : au-delà, utiliser la commande), et la fiche d'un lieu un bouton « Géocoder ». Les réponses en cache se consultent dans « Géocodage › Réponses en cache » ; supprimer une réponse la fait redemander (utile après avoir corrigé le nom d'un lieu introuvable).

Données cartographiques : © les contributeurs d'[OpenStreetMap](https://www.openstreetmap.org/copyright), sous licence [ODbL](https://opendatacommons.org/licenses/odbl/). Communes : API Découpage administratif (geo.api.gouv.fr).

## API

Les affichages (réseau, arbre, frise, carte) lisent les données par une API JSON, versionnée dans l'URL (`/api/v1/`). Avec `runserver` lancé, sa documentation interactive est sur **<http://127.0.0.1:8000/api/v1/docs>** : chaque point d'accès, chaque champ décrit, et un bouton « Try it out » pour l'essayer. Elle est servie par le projet, sans CDN ; le schéma OpenAPI brut est sur `/api/v1/openapi.json`.

- `GET /api/v1/reseau?personne={id}&degres=2` : pour le graphe en réseau, les personnes à `degres` degrés au plus d'une personne (de 0 à 200, 2 par défaut ; un degré est un saut vers un parent, un enfant ou un conjoint), chacune avec sa distance, et les unions et filiations qui les relient. Sans `personne`, toute la base. Au plus `limite` personnes (5 000 par défaut, 10 000 au plus), les plus proches d'abord.
- `GET /api/v1/parente/{id}/{autre}` : comment la première personne est liée à la seconde : la phrase, les liens et le chemin.
- `PUT /api/v1/reseau/positions` : enregistre la disposition du graphe en réseau, un lot de positions `{"positions": [{"person": 12, "x": 10.5, "y": -40}]}` (5 000 au plus, coordonnées de −1 000 000 à 1 000 000) ; la réponse indique le nombre de positions enregistrées et les personnes inconnues (`unknown`). `DELETE /api/v1/reseau/positions` efface toute la disposition. Ces écritures exigent le jeton CSRF de Django (en-tête `X-CSRFToken`, celui du cookie `csrftoken` posé par la page du réseau) ; `GET /api/v1/reseau` donne la position de chaque personne (`position`, ou null).
- Avec `profondeur=true`, les points d'accès du réseau (avec `personne`), de l'arbre, de la frise et de la carte (avec `personne`) donnent aussi dans `depth` le nombre de degrés ou de générations connus, au-delà même de ceux demandés : les pages s'en servent pour borner leurs curseurs.
- `GET /api/v1/arbre/{id}?ascendants=3&descendants=3` : l'arbre centré sur une personne (de 0 à 100 générations de chaque côté, 3 par défaut) : personnes, unions et filiations en listes à plat, reliées par leurs identifiants. Avec `fratrie=true`, ajoute les frères et sœurs de la personne centrale (germains, demi-, adoptifs ou incertains).
- `GET /api/v1/frise/{id}?ascendants=0&descendants=3&conjoints=true` : pour la frise, une personne, ses ascendants (de 0 à 100 générations, aucune par défaut) et sa descendance (de 0 à 100, 3 par défaut), chacun avec **tous** ses événements en ordre chronologique (dates complètes : bornes, précision, clé de tri ; les dates non interprétées sont gardées), les unions avec leurs événements, les filiations, et l'étendue des dates pour l'axe. Les générations suivent la convention de l'arbre (positives vers les ascendants). Avec `conjoints=false`, les conjoints restent listés mais sans leurs événements.
- `GET /api/v1/carte` : pour la carte, les lieux localisés et les événements qui s'y rattachent, avec leurs personnes et unions, et les filiations des personnes nées ou baptisées sur la carte. Sans paramètre, toute la base ; avec `personne={id}`, sa lignée (les deux branches), filtrable par `branche=ascendants` ou `branche=descendants` et `generations=N` (3 par défaut, 100 au plus, 0 pour la personne seule) ; `branche` et `generations` ne s'emploient qu'avec `personne`. Un lieu sans coordonnées se rabat sur le lieu englobant le plus proche qui en a (marqué `approximate`) ; les événements sans lieu localisable sont seulement comptés. Au plus `limite` événements (5 000 par défaut, 10 000 au plus), les plus anciens d'abord.
- `GET /api/v1/personnes/{id}` : le résumé d'une personne (nom, naissance, décès).
- `GET /api/v1/personnes?q=jean dupont&limite=20` : recherche par le nom et les prénoms, sans tenir compte des accents ni de la casse (« eloise » trouve Éloïse), chaque mot devant être trouvé (`limite` : 20 résultats par défaut, 100 au plus).

L'API est ouverte, comme le reste de l'outil, qui tourne en local ; seules ses écritures demandent le jeton CSRF, pour qu'une autre page ouverte dans le navigateur ne puisse pas les faire. Le contrat (forme des réponses, version, façon de le faire évoluer) est décrit dans [docs/architecture.md](docs/architecture.md#le-contrat-json).

## Styles et icônes

Les styles utilisent [Tailwind CSS](https://tailwindcss.com/) v4 par son CLI autonome (sans Node) ; les icônes sont les [Material Symbols](https://fonts.google.com/icons) (style Rounded), servies localement : tout fonctionne hors ligne.

Installer le CLI une fois (téléchargement d'environ 110 Mo, somme de contrôle vérifiée, binaire placé dans `bin/`, non versionné) :

```bash
python scripts/tailwind.py install
```

Compiler la feuille de styles (`static/src/app.css` vers `static/css/app.css`, fichier généré et non versionné) :

```bash
python scripts/tailwind.py build   # compilation unique, minifiée
python scripts/tailwind.py watch   # recompilation automatique pendant le développement
```

À relancer après chaque modification des gabarits (ou laisser `watch` tourner à côté de `runserver`) : Tailwind ne génère que les classes trouvées dans `templates/` et `apps/*/templates/`.

- Couleurs du thème (inspirées de Material 3) : bloc `@theme` de `static/src/app.css` (`bg-primary`, `text-on-surface`…).
- Gabarit de base : `templates/base.html` (blocs `title`, `head` et `content`).
- Composants réutilisables dans `templates/components/` : `icon.html`, `button.html`, `icon_button.html`, `range.html`, `help_button.html`, `nav_link.html`, `nav_menu.html` ; le cadre d'une carte de contenu est la classe `card` (`static/src/app.css`). Leurs paramètres sont décrits en tête de chaque fichier. Exemple : `{% include "components/icon.html" with name="home" %}`.
- Police et CSS des icônes : `static/fonts/` (licence Apache 2.0).
- Tailwind lit aussi les modules des affichages (`static/js/**/*.js`), qui emploient des classes du thème.

### Leaflet

La carte utilise [Leaflet](https://leafletjs.com/) **1.9.4** (licence BSD-2-Clause) et [Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster) **1.5.3** (licence MIT), copiés dans le dépôt (`static/vendor/leaflet/`, `static/vendor/leaflet.markercluster/`) comme D3.js, et mis à jour de la même façon par `scripts/update-leaflet.sh 1.9.4 1.5.3`.

### D3.js

Le graphe en réseau, l'arbre et la frise utilisent [D3.js](https://d3js.org/) **7.9.0** (licence ISC), copié dans le dépôt (`static/vendor/d3/d3.min.js`, avec `LICENSE`) : aucun CDN, et rien n'est à installer. Les modules des affichages (`static/js/`) sont des modules ES natifs, sans Node ni outil de construction.

Provenance : le fichier `dist/d3.min.js` de l'archive du paquet npm `d3`, téléchargée du registre npm, dont l'empreinte SHA-512 a été vérifiée contre celle que publie le registre (`dist.integrity`). Pour changer de version :

```bash
scripts/update-d3.sh 7.9.0   # numéro de la version voulue
```

Ce script d'entretien est en Bash : sous Windows, le lancer dans Git Bash (`python3`, `curl` et `openssl` requis). Il télécharge l'archive, vérifie son empreinte (et s'arrête si elle ne correspond pas), copie `d3.min.js` et la licence, et note la version (`VERSION`) et l'empreinte SHA-256 du fichier copié (`SHA256SUMS`, vérifiée par les tests). Mettre ensuite à jour la version citée ici, et vérifier le graphe à l'écran (D3 v7 ; une version majeure peut changer l'API).

## Organisation du code

- `config/` : réglages et routes du projet.
- `apps/` : les applications Django (`apps/genealogy` : le domaine et sa saisie par l'administration ; `apps/core` : pages générales ; `apps/gedcom` : import GEDCOM ; `apps/geocoding` : géocodage des lieux ; `apps/api` : l'API JSON des affichages ; `apps/documents` : les documents, scans et PDF, et leurs fichiers ; `apps/layouts` : la disposition enregistrée des affichages, aujourd'hui les positions du graphe en réseau).
- `templates/`, `static/` : gabarits et fichiers statiques communs ; `static/js/` : les modules JavaScript des affichages (`reseau/`, `arbre/`, `frise/`, `carte/`) et leur code commun (`shared/`) ; `static/vendor/` : D3.js et Leaflet.
- `tests/` : les tests du JavaScript (`js/`, `browser/`) ; ceux du Python sont dans chaque application.

Les couches, les règles de dépendances et leur vérification sont décrites dans [docs/architecture.md](docs/architecture.md).

## Tests et qualité

```bash
ruff format .        # formater le code
ruff check .         # lint (ajouter --fix pour corriger ce qui peut l'être)
pytest               # tests (dont les règles d'import des modules JavaScript)
lint-imports         # règles de dépendances entre applications
python manage.py makemigrations --check --dry-run   # migrations à jour
```

La CI (GitHub Actions) vérifie à chaque PR et sur `main` : formatage, lint, règles d'architecture, migrations à jour et tests (dont la validation HTML). Une deuxième tâche teste le [JavaScript](#javascript). Une troisième, sous Windows, compile les styles, crée la base, lance les tests et vérifie que l'application répond. La configuration de ruff et de pytest est dans `pyproject.toml` ; les tests sont rangés dans un dossier `tests/` de chaque application.

### JavaScript

Les affichages ont leurs propres tests, dans `tests/`, lancés à part :

```bash
node --test "tests/js/*.test.mjs"   # calculs : positions, barres de vie, chemins, migrations
pytest tests/browser                # pages dans Chromium
```

Les premiers demandent [Node.js](https://nodejs.org/) 22.7 ou plus récent, sans rien d'autre à installer. L'application, elle, n'a pas besoin de Node. Les seconds demandent Playwright, son navigateur et les styles compilés :

```bash
pip install -r requirements-browser.txt
playwright install chromium          # ou CHROMIUM_PATH=/chemin/vers/chromium
python scripts/tailwind.py build
```

Ils ouvrent chaque affichage à plusieurs tailles de fenêtre, sur une famille fictive : aucune erreur JavaScript, page sans défilement, dessin visible en entier, puis les gestes communs (sélection, précédent, Échap, double-clic, lien de parenté). Un nouvel affichage s'ajoute à `GRAPHS` ou à `MAPS`, en tête de `tests/browser/test_displays.py`.

### Validation HTML

Les pages principales sont validées par le [Nu Html Checker](https://validator.github.io/validator/) du W3C, **exécuté en local** (jamais le service en ligne, qui recevrait des données familiales). L'installer une fois, avec le Java qui le fait tourner (Linux ou Windows x86_64 ; environ 90 Mo à télécharger, versions épinglées et sommes de contrôle vérifiées, le tout dans `.vnu/`, non versionné) :

```bash
python manage.py install_validator
pytest apps/core/tests/test_html_validation.py   # ou simplement pytest
```

Sans validateur, ces tests sont ignorés (`pytest -rs` affiche pourquoi) ; avec `REQUIRE_HTML_VALIDATOR=1`, comme en CI, ils échouent. Erreurs et avertissements font échouer le test, avec la ligne et le message du validateur. Sur une autre plateforme, indiquer un exécutable `vnu` installé autrement dans `VNU_PATH`.

Les pages validées sont listées dans `PAGES`, en tête de `apps/core/tests/test_html_validation.py` : une ligne par page, ajoutée dans la PR qui crée la page ; la clôture d'un milestone qui touche au HTML vérifie que cette liste couvre ses pages. Les pages de l'administration n'y sont pas, car le balisage propre à Django produit des messages que le projet ne maîtrise pas ; celles qui contiennent un gabarit à nous (la fiche d'un lieu, avec le bouton « Géocoder ») sont validées à part, en écartant ces seuls messages connus. Les versions du validateur et de Java sont épinglées dans `apps/core/html_validation.py`.

## Contribuer

Les conventions (commits et titres de PR, branches, issues, langue) sont dans [CONTRIBUTING.md](CONTRIBUTING.md).

## Avancement

Le travail est suivi en [issues regroupées en milestones](https://github.com/tanguycadoux/genealogie/milestones).

### Milestones terminés

- **M1 · Socle** : projet Django, Tailwind et Material Symbols servis en local, ruff, pytest et CI, documentation de l'architecture et vérification des dépendances entre couches.
- **M2 · Modèle de données** : dates incertaines (en français et en GEDCOM), personnes, unions et filiations, événements et lieux, sources et citations, requêtes de parenté, saisie par l'administration de Django, validation HTML automatique en CI.
- **M3 · Import des données** : import GEDCOM avec rapport et simulation (`--dry-run`), code INSEE des communes conservé à l'import, géocodage des lieux à la demande (API Découpage administratif puis Nominatim, avec cache), par une commande ou depuis l'administration.
- **M4 · API des affichages** : contrat JSON v1 avec django-ninja, arbre centré sur une personne (avec sa fratrie), frise d'une descendance avec tous ses événements, carte des événements avec repli sur le lieu englobant localisé, documentation OpenAPI interactive servie en local, conventions de nommage et vérification du titre des PR.
- **M5 · Graphe en réseau** : recherche d'une personne sans accents ni casse sur l'accueil, fiche personne complète, API du réseau (voisinage sur *n* degrés ou toute la base), graphe de forces avec D3.js servi en local (panneau de la personne, réseau proche, recentrage, historique), disposition du graphe enregistrée en base (écritures de l'API protégées par le jeton CSRF), vérification des imports des modules JavaScript.
- **M6 · Arbre classique** : arbre centré sur une personne, une ligne par génération (ascendants au-dessus, descendants au-dessous), unions, remariages, demi-fratries et implexe, panneau de la personne et recentrage, zoom et déplacement, réglage des générations et de la fratrie dans l'adresse.
- **M7 · Frise verticale** : frise d'une personne où le temps s'écoule de haut en bas, ses ascendants et ses descendants (paramètre `ascendants` ajouté à l'API de la frise), une barre de vie par personne rattachée à ses parents, dates incertaines en dégradé, tirets ou pointillés, personnes sans décès connu considérées comme vivantes, zoom sur une période sans jamais dépasser aujourd'hui, page qui tient dans la fenêtre.
- **M8 · Carte** : carte des lieux sur un fond OpenStreetMap (Leaflet servi en local), marqueurs regroupés, filtre par personne et par branche ; page des migrations avec les déplacements, les liens parents → enfants et la répartition de la famille à une année donnée ; menu « Cartes » dans l'en-tête ; style « verre dépoli » des éléments flottants.
- **M9 · Documents** : scans et PDF (PDF, JPEG, PNG, WebP, plusieurs images réunies en un PDF), stockés hors du dépôt et servis par l'application ; personnes d'un document avec leur rôle ; preuves (événement, union ou personne, à telle page) qui créent les sources et les citations ou se rattachent à celles d'un import ; dépôt, cote et lien saisis sur le document ; fusion des sources en double ; vignettes, galerie sur la fiche et page d'un document.
- **M10 · Chemin de parenté** : lien entre deux personnes nommé en français, liens du sang avant les alliances (API `/api/v1/parente/`), avec un même outil sur le réseau, l'arbre, la frise et la carte des lieux, sans page à part : choix par la recherche ou par Ctrl+clic, phrase dans les deux sens, chemin mis en évidence sur le dessin, personnes absentes de l'arbre ou de la frise signalées.
- **M14 · Affichages en pleine page** : réseau, arbre, éventail, frise et cartes jusqu'aux bords de la fenêtre, sans défilement de la page, ouverts sur toutes les générations ; la même boîte en haut à gauche (nom de la personne et croix, recherche, réglages, décompte, légende et aide) et la même vue d'ensemble avec zoom en bas à gauche ; boîte repliée sur téléphone, debout ou couché ; gabarits et socle JavaScript communs aux affichages.
- **M16 · Code plus simple à maintenir** : tests du JavaScript (calculs avec Node, pages dans Chromium) dans leur propre tâche de CI ; zone de dessin, info-bulle, couleurs et traits communs aux affichages ; services du domaine rangés par sujet ; bornes des réglages définies une seule fois pour l'API et les pages ; documentation d'architecture réduite aux règles et à leurs raisons.
