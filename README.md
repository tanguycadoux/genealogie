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

```bash
python manage.py runserver
```

L'application est sur <http://127.0.0.1:8000/>, l'administration sur <http://127.0.0.1:8000/admin/>.

Après une mise à jour du dépôt (`git pull`, changement de branche), relancer `pip install -r requirements-dev.txt`, `python manage.py migrate` et `scripts/tailwind.sh build`.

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
- `apps/` : les applications Django (`apps/core` : pages générales).
- `templates/`, `static/` : gabarits et fichiers statiques communs.

Les couches, les règles de dépendances et leur vérification sont décrites dans [docs/architecture.md](docs/architecture.md).

## Tests et qualité

```bash
ruff format .        # formater le code
ruff check .         # lint (ajouter --fix pour corriger ce qui peut l'être)
pytest               # tests
lint-imports         # règles de dépendances entre applications
```

La CI (GitHub Actions) vérifie à chaque PR et sur `main` : formatage, lint, règles d'architecture, migrations à jour et tests. La configuration de ruff et de pytest est dans `pyproject.toml` ; les tests sont rangés dans un dossier `tests/` de chaque application.

## Avancement

Le travail est suivi en [issues regroupées en milestones](https://github.com/tanguycadoux/genealogie/milestones).

### Milestones terminés

- **M1 · Socle** : projet Django, Tailwind et Material Symbols servis en local, ruff, pytest et CI, documentation de l'architecture et vérification des dépendances entre couches.
