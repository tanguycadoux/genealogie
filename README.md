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

Après une mise à jour du dépôt, relancer `pip install -r requirements-dev.txt` et `python manage.py migrate`.

## Organisation du code

- `config/` : réglages et routes du projet.
- `apps/` : les applications Django (`apps/core` : pages générales).
- `templates/`, `static/` : gabarits et fichiers statiques communs.

Les règles d'architecture seront décrites dans `docs/architecture.md` (#4).

## Tests et qualité

```bash
ruff format .        # formater le code
ruff check .         # lint (ajouter --fix pour corriger ce qui peut l'être)
pytest               # tests
```

La CI (GitHub Actions) vérifie à chaque PR et sur `main` : formatage, lint, migrations à jour et tests. La configuration de ruff et de pytest est dans `pyproject.toml` ; les tests sont rangés dans un dossier `tests/` de chaque application.
