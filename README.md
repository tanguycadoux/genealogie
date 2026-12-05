# Généalogie

Outil personnel pour représenter un arbre généalogique : arbre classique, frise verticale descendante et carte.

## Installation

Prérequis : Python 3.12 ou plus récent.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Dans `.env`, remplacer `SECRET_KEY` par une clé générée avec :

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Puis créer la base et un compte administrateur :

```bash
python manage.py migrate
python manage.py createsuperuser
```

## Lancement

Compiler d'abord la feuille de styles (voir [Styles et icônes](#styles-et-icônes)), puis :

```bash
python manage.py runserver
```

L'application est sur <http://127.0.0.1:8000/>, l'administration sur <http://127.0.0.1:8000/admin/>.

Les données s'importent d'un fichier GEDCOM (voir [Import d'un fichier GEDCOM](#import-dun-fichier-gedcom)) ou se saisissent dans l'administration, avec le compte créé par `createsuperuser` : personnes, unions (partenaires et enfants), événements, lieux, sources et citations. Les dates s'écrivent en français, y compris incertaines : « 12/03/1901 », « mars 1901 », « v. 1850 », « avant 1900 », « entre 1820 et 1825 »…

Après une mise à jour du dépôt (`git pull`, changement de branche), relancer `pip install -r requirements-dev.txt`, `python manage.py migrate` et `scripts/tailwind.sh build`.

## Import d'un fichier GEDCOM

Un arbre exporté d'un logiciel de généalogie (GEDCOM 5.5.1, en UTF-8, avec ou sans BOM) s'importe dans une base **vide** :

```bash
python manage.py migrate
python manage.py import_gedcom ~/chemin/vers/arbre.ged --dry-run   # simulation : rapport, rien d'enregistré
python manage.py import_gedcom ~/chemin/vers/arbre.ged             # import réel
```

L'import crée personnes, unions, filiations, événements, lieux (avec leurs coordonnées), sources et citations, en une seule transaction : en cas d'erreur, rien n'est enregistré. Il affiche un rapport : nombres d'éléments créés, éléments ignorés (médias `OBJE`, repris par #20 ; codes postaux des lieux ; le code INSEE, lui, est conservé sur la commune), puis les avertissements par catégorie avec quelques exemples localisés par numéro de ligne et identifiant (`--exemples N` pour en voir plus). Le rapport ne cite jamais le contenu du fichier.

- Les dates qui ne se lisent pas (calendrier julien ou républicain, texte libre…) sont conservées telles quelles et signalées.
- Une base qui contient déjà des personnes est refusée, pour ne pas tout dupliquer en relançant l'import. `--force` ajoute quand même le fichier aux données existantes, sans rien supprimer ni fusionner (les lieux de même nom au même endroit sont réutilisés) ; un fichier déjà importé (mêmes identifiants GEDCOM) reste refusé.
- Pour repartir de zéro : supprimer `db.sqlite3`, puis `python manage.py migrate` et `createsuperuser`.

**Le fichier `.ged` contient des données familiales : ne jamais le placer dans le dépôt.** Le garder hors du dossier du projet ; `.gitignore` écarte de toute façon les fichiers `*.ged`, sauf le fichier fictif des tests (`apps/gedcom/tests/data/exemple.ged`).

## Styles et icônes

Les styles utilisent [Tailwind CSS](https://tailwindcss.com/) v4 par son CLI autonome (sans Node) ; les icônes sont les [Material Symbols](https://fonts.google.com/icons) (style Rounded), servies localement : tout fonctionne hors ligne.

Installer le CLI une fois (téléchargement d'environ 110 Mo, somme de contrôle vérifiée, binaire placé dans `bin/`, non versionné) :

```bash
scripts/install-tailwind.sh
```

Compiler la feuille de styles (`static/src/app.css` vers `static/css/app.css`, fichier généré et non versionné) :

```bash
scripts/tailwind.sh build   # compilation unique, minifiée
scripts/tailwind.sh watch   # recompilation automatique pendant le développement
```

À relancer après chaque modification des gabarits (ou laisser `watch` tourner à côté de `runserver`) : Tailwind ne génère que les classes trouvées dans `templates/` et `apps/*/templates/`.

- Couleurs du thème (inspirées de Material 3) : bloc `@theme` de `static/src/app.css` (`bg-primary`, `text-on-surface`…).
- Gabarit de base : `templates/base.html` (blocs `title`, `head` et `content`).
- Composants réutilisables dans `templates/components/` : `icon.html`, `button.html`, `card.html` ; leurs paramètres sont décrits en tête de chaque fichier. Exemple : `{% include "components/icon.html" with name="home" %}`.
- Police et CSS des icônes : `static/fonts/` (licence Apache 2.0).

## Organisation du code

- `config/` : réglages et routes du projet.
- `apps/` : les applications Django (`apps/genealogy` : le domaine et sa saisie par l'administration ; `apps/core` : pages générales ; `apps/gedcom` : import GEDCOM).
- `templates/`, `static/` : gabarits et fichiers statiques communs.

Les couches, les règles de dépendances et leur vérification sont décrites dans [docs/architecture.md](docs/architecture.md).

## Tests et qualité

```bash
ruff format .        # formater le code
ruff check .         # lint (ajouter --fix pour corriger ce qui peut l'être)
pytest               # tests
lint-imports         # règles de dépendances entre applications
```

La CI (GitHub Actions) vérifie à chaque PR et sur `main` : formatage, lint, règles d'architecture, migrations à jour et tests (dont la validation HTML). La configuration de ruff et de pytest est dans `pyproject.toml` ; les tests sont rangés dans un dossier `tests/` de chaque application.

### Validation HTML

Les pages principales sont validées par le [Nu Html Checker](https://validator.github.io/validator/) du W3C, **exécuté en local** (jamais le service en ligne, qui recevrait des données familiales). Installer une fois sa version autonome (Linux x86_64, sans Java ; téléchargement d'environ 65 Mo, version épinglée et somme de contrôle vérifiée, placée dans `.vnu/`, non versionné) :

```bash
python manage.py install_validator
pytest apps/core/tests/test_html_validation.py   # ou simplement pytest
```

Sans validateur, ces tests sont ignorés (`pytest -rs` affiche pourquoi) ; avec `REQUIRE_HTML_VALIDATOR=1`, comme en CI, ils échouent. Erreurs et avertissements font échouer le test, avec la ligne et le message du validateur. Sur une autre plateforme, indiquer un exécutable `vnu` installé autrement dans `VNU_PATH`.

Les pages validées sont listées dans `PAGES`, en tête de `apps/core/tests/test_html_validation.py` : une ligne par page, ajoutée dans la PR qui crée la page ; la clôture d'un milestone qui touche au HTML vérifie que cette liste couvre ses pages. La version du validateur est épinglée dans `apps/core/html_validation.py`.

## Avancement

Le travail est suivi en [issues regroupées en milestones](https://github.com/tanguycadoux/genealogie/milestones).

### Milestones terminés

- **M1 · Socle** : projet Django, Tailwind et Material Symbols servis en local, ruff, pytest et CI, documentation de l'architecture et vérification des dépendances entre couches.
- **M2 · Modèle de données** : dates incertaines (en français et en GEDCOM), personnes, unions et filiations, événements et lieux, sources et citations, requêtes de parenté, saisie par l'administration de Django, validation HTML automatique en CI.
