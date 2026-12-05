# Contribuer

Conventions de nommage et de travail du projet. Les commandes (installation, tests, validation HTML) sont dans le [README](README.md).

## Commits et titres de PR

Format [Conventional Commits](https://www.conventionalcommits.org/fr/), description en français :

```
type(scope): description
type: description
```

- **Description** : en minuscule au début, sans point final, à l'infinitif ou en groupe nominal. Le numéro de l'issue se met à la fin, entre parenthèses : `(#12)`.
- **Type** (liste fermée) :

  | Type | Pour |
  | --- | --- |
  | `feat` | une fonctionnalité |
  | `fix` | une correction |
  | `docs` | la documentation seule |
  | `refactor` | une réorganisation du code sans changement de comportement |
  | `perf` | une amélioration des performances |
  | `test` | les tests seuls |
  | `build` | les dépendances, l'installation, les scripts |
  | `ci` | l'intégration continue (GitHub Actions) |
  | `chore` | l'entretien, dont les clôtures de milestone |

- **Scope** (facultatif, liste fermée) : le domaine touché. Il est conseillé dès qu'un seul domaine est concerné, et omis quand le changement est transversal (une clôture de milestone, un changement qui touche plusieurs domaines). Plusieurs scopes se séparent par une virgule : `fix(arbre,api): …`.

  | Scope | Domaine |
  | --- | --- |
  | `dates` | dates généalogiques incertaines |
  | `personnes` | personnes, unions et filiations, requêtes de parenté |
  | `evenements` | événements |
  | `lieux` | lieux |
  | `sources` | sources et citations |
  | `documents` | documents et médias |
  | `gedcom` | import GEDCOM |
  | `geocodage` | géocodage des lieux |
  | `api` | API JSON des affichages |
  | `reseau` | graphe en réseau |
  | `arbre` | arbre classique |
  | `frise` | frise verticale |
  | `carte` | carte |
  | `fiche` | fiche personne et navigation |
  | `admin` | saisie par l'administration de Django |
  | `styles` | thème, gabarits communs, icônes |
  | `architecture` | couches, règles de dépendances, `docs/architecture.md` |
  | `ci` | intégration continue |

  Les scopes s'écrivent sans accent. Un nouveau domaine s'ajoute ici et dans `.github/workflows/titre-pr.yml`, dans la même PR.

Exemples tirés de l'historique :

```
feat(api): contrat JSON et API de l'arbre (#13)
feat: géocodage des lieux (#12)
fix: fratrie incertaine quand la filiation est de nature inconnue (#10)
docs(architecture): renuméroter les milestones après l'ajout du graphe en réseau (#44)
chore: clôture de M3 (élagage des tests, validation HTML, README)
```

Le titre des PR est vérifié par GitHub Actions (`.github/workflows/titre-pr.yml`), à l'ouverture et à chaque modification du titre. Les messages de commit ne sont pas vérifiés, mais suivent la même règle.

## Branches

`type/sujet`, avec le type d'un commit et un sujet court, en minuscules, sans accent, mots séparés par des tirets. Le numéro de l'issue peut précéder le sujet :

```
feat/13-api-arbre
feat/documents-modele
chore/cloture-m05
```

## Issues et milestones

- En français clair, sans préfixe de type : « Import GEDCOM », « Géocodage des lieux ».
- Milestones : « Mx · Thème », par exemple « M4 · API des affichages ».
- Corps d'une issue : le contexte en quelques lignes, puis une section **À faire** (liste de cases ou de points) et, si besoin, « Dépend de #n ».

## Pull requests

- **Une PR par issue**, avec `Closes #n` dans sa description, qui explique aussi les choix faits.
- **Clôture d'un milestone** : sans issue, une branche `chore/cloture-mXX` et sa PR `chore: clôture de Mx (…)` : élagage des tests, validation HTML des pages du milestone, mise à jour du README.
- **Avant d'ouvrir une PR**, les vérifications de la CI doivent passer en local : formatage et lint (ruff), règles d'architecture (`lint-imports`), migrations à jour (`python manage.py makemigrations --check --dry-run`), tests et validation HTML (pytest). Les autres commandes sont dans le README, section [Tests et qualité](README.md#tests-et-qualité).

## Langue

- **Français** : commentaires, docstrings, documentation, messages (interface, erreurs, commandes), URL et paramètres de l'API (`/api/v1/arbre/{id}?ascendants=3`).
- **Anglais** : les identifiants du code (classes, fonctions, champs des modèles : `Person`, `given_names`) et les clés JSON de l'API (`given_names`, `birth`), comme les noms des modèles dont elles viennent.
