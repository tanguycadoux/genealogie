"""Modèles du domaine : personnes, unions, filiations, lieux, événements et sources.

Un lien familial passe toujours par une union : un enfant est rattaché à une
union (filiation), et une union réunit jusqu'à deux partenaires. Un parent
inconnu est un partenaire vide ; un enfant sans parent connu n'a simplement
aucune filiation.

Les requêtes de parenté (parents, fratrie, ascendants…) ne sont pas ici : elles
appartiennent à la couche `services` (voir docs/architecture.md).

Un événement (naissance, mariage…) a un sujet : une personne ou une union. Les autres
personnes présentes (témoins, parrain, marraine…) y participent avec un rôle. Un
événement peut avoir lieu dans un lieu, rangé dans une hiérarchie (commune dans un
département, dans un pays…).

Une source (registre, acte, ouvrage…) est citée à l'appui d'un événement, d'une
personne ou d'une union : la citation précise où, dans la source, se trouve
l'information.
"""

import unicodedata
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Prefetch, Q

from apps.genealogy.fields import GenealogicalDateField


def main_events_prefetch(kinds):
    """Préchargement des événements ``kinds`` d'une liste de personnes ou d'unions, avec
    leur lieu, en une requête : à passer à ``prefetch_related`` (voir
    :meth:`PersonQuerySet.with_main_events`) ou à ``prefetch_related_objects`` pour des
    objets déjà chargés. Le résultat est lu par :func:`_main_event`."""
    return Prefetch(
        "events",
        queryset=Event.objects.filter(kind__in=kinds).select_related("place"),
        to_attr="_main_events",
    )


def _main_event(subject, kind, allowed_kinds):
    """Premier événement ``kind`` du sujet (personne ou union) : le plus ancien d'abord,
    ceux sans date en dernier (ordre de :class:`Event`), ou ``None``.

    Lit le préchargement de :func:`main_events_prefetch` s'il existe ; sinon, une requête.
    """
    if kind not in allowed_kinds:
        raise ValueError(f"{kind!r} n'est pas un événement principal de ce sujet.")
    prefetched = getattr(subject, "_main_events", None)
    if prefetched is not None:
        return next((event for event in prefetched if event.kind == kind), None)
    if subject.pk is None:
        return None
    return subject.events.filter(kind=kind).select_related("place").first()


# Recherche par le nom

# Lettres liées que la décomposition Unicode ne sépare pas.
_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae"})


def normalize_search_text(text: str) -> str:
    """Forme de recherche d'un texte : sans accents ni casse, espaces réduits.

    « Éloïse  LE GOËL » → « eloise le goel », « Œuvray » → « oeuvray ». Sert à la fois
    pour la colonne :attr:`Person.search_name` et pour les mots cherchés.
    """
    decomposed = unicodedata.normalize("NFKD", text.translate(_LIGATURES))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


class PersonQuerySet(models.QuerySet):
    def bulk_create(self, objs, *args, **kwargs):
        """Comme ``QuerySet.bulk_create``, en tenant à jour :attr:`Person.search_name`
        (``save()`` n'est pas appelé ; l'import GEDCOM passe par ici)."""
        objs = list(objs)
        for person in objs:
            person.update_search_name()
        return super().bulk_create(objs, *args, **kwargs)

    def bulk_update(self, objs, fields, *args, **kwargs):
        """Comme ``QuerySet.bulk_update`` ; si les noms changent, :attr:`Person.search_name`
        suit."""
        objs, fields = list(objs), list(fields)
        if {"surname", "given_names"} & set(fields):
            for person in objs:
                person.update_search_name()
            if "search_name" not in fields:
                fields.append("search_name")
        return super().bulk_update(objs, fields, *args, **kwargs)

    def search(self, query: str):
        """Personnes dont les prénoms et le nom contiennent chacun des mots de ``query``,
        sans tenir compte des accents ni de la casse (« eloise » trouve Éloïse). Aucune
        si ``query`` n'a aucun mot."""
        words = normalize_search_text(query).split()
        if not words:
            return self.none()
        people = self
        for word in words:
            people = people.filter(search_name__contains=word)
        return people

    def with_main_events(self):
        """Précharge les événements principaux (naissance, baptême, décès, inhumation)
        et leur lieu, en deux requêtes de plus pour toute la liste : les propriétés
        :attr:`Person.birth`, :attr:`Person.death`… ne font alors plus de requête."""
        return self.prefetch_related(main_events_prefetch(Event.MAIN_PERSON_KINDS))


class UnionQuerySet(models.QuerySet):
    def with_main_events(self):
        """Précharge le mariage de chaque union et son lieu, en deux requêtes de plus
        pour toute la liste : :attr:`Union.marriage` ne fait alors plus de requête."""
        return self.prefetch_related(main_events_prefetch(Event.MAIN_UNION_KINDS))


class Person(models.Model):
    """Une personne de l'arbre.

    Les dates et lieux (naissance, décès…) sont portés par des événements
    (:class:`Event`), pas par la personne elle-même : voir :attr:`birth`,
    :attr:`death` et :meth:`PersonQuerySet.with_main_events`.
    """

    class Sex(models.TextChoices):
        # Les valeurs reprennent celles du GEDCOM (`SEX M/F/X/U`).
        MALE = "M", "Masculin"
        FEMALE = "F", "Féminin"
        OTHER = "X", "Autre"
        UNKNOWN = "U", "Inconnu"

    surname = models.CharField(
        "nom de famille",
        max_length=200,
        blank=True,
        help_text="Nom de naissance.",
    )
    given_names = models.CharField("prénoms", max_length=200, blank=True)
    sex = models.CharField("sexe", max_length=1, choices=Sex, default=Sex.UNKNOWN)
    notes = models.TextField("notes", blank=True)
    gedcom_id = models.CharField(
        "identifiant GEDCOM",
        max_length=100,
        blank=True,
        help_text="Identifiant de la personne dans le fichier GEDCOM importé (ex. « @I1@ »).",
    )
    # Prénoms et nom sans accents ni casse (voir normalize_search_text), pour la recherche.
    # Une colonne plutôt qu'une fonction SQL : SQLite ne sait ni retirer les accents, ni
    # ignorer la casse hors ASCII, et la colonne marche avec toute base.
    # Tenu à jour par save(), bulk_create() et bulk_update() ; pas par QuerySet.update().
    search_name = models.TextField("nom de recherche", blank=True, editable=False)

    objects = PersonQuerySet.as_manager()

    class Meta:
        verbose_name = "personne"
        verbose_name_plural = "personnes"
        ordering = ["surname", "given_names", "pk"]
        indexes = [
            models.Index(fields=["surname", "given_names"], name="person_name_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["gedcom_id"],
                condition=~Q(gedcom_id=""),
                name="person_unique_gedcom_id",
                violation_error_message="Une personne porte déjà cet identifiant GEDCOM.",
            ),
        ]

    def __str__(self):
        name = " ".join(part for part in (self.given_names, self.surname.upper()) if part)
        return name or "(sans nom)"

    def save(self, *args, **kwargs):
        self.update_search_name()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and {"surname", "given_names"} & set(update_fields):
            kwargs["update_fields"] = {*update_fields, "search_name"}
        super().save(*args, **kwargs)

    def update_search_name(self):
        """Recalcule :attr:`search_name` à partir des prénoms et du nom."""
        self.search_name = normalize_search_text(f"{self.given_names} {self.surname}")

    # Événements principaux

    def main_event(self, kind):
        """Premier événement de ce type dont la personne est le sujet (le plus ancien
        d'abord, ceux sans date en dernier), ou ``None``.

        Plusieurs événements du même type peuvent coexister (sources contradictoires).
        Sans :meth:`PersonQuerySet.with_main_events`, chaque appel fait une requête.
        """
        return _main_event(self, kind, Event.MAIN_PERSON_KINDS)

    @property
    def birth(self):
        return self.main_event(Event.Kind.BIRTH)

    @property
    def baptism(self):
        return self.main_event(Event.Kind.BAPTISM)

    @property
    def death(self):
        return self.main_event(Event.Kind.DEATH)

    @property
    def burial(self):
        return self.main_event(Event.Kind.BURIAL)


class Union(models.Model):
    """Une union entre deux partenaires, dont chacun peut être inconnu.

    Une personne peut appartenir à plusieurs unions (remariages) : les enfants
    de chacune sont alors demi-frères et sœurs des enfants des autres.
    """

    class Kind(models.TextChoices):
        MARRIAGE = "marriage", "Mariage"
        CIVIL_PARTNERSHIP = "civil_partnership", "PACS"
        COHABITATION = "cohabitation", "Union libre"
        OTHER = "other", "Autre"
        UNKNOWN = "unknown", "Inconnu"

    # SET_NULL : supprimer une personne ne supprime pas ses unions. Le partenaire
    # devient inconnu et les enfants de l'union restent frères et sœurs.
    partner1 = models.ForeignKey(
        Person,
        verbose_name="partenaire 1",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unions_as_partner1",
    )
    partner2 = models.ForeignKey(
        Person,
        verbose_name="partenaire 2",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unions_as_partner2",
    )
    kind = models.CharField("type", max_length=20, choices=Kind, default=Kind.UNKNOWN)
    notes = models.TextField("notes", blank=True)
    gedcom_id = models.CharField(
        "identifiant GEDCOM",
        max_length=100,
        blank=True,
        help_text="Identifiant de la famille dans le fichier GEDCOM importé (ex. « @F1@ »).",
    )

    objects = UnionQuerySet.as_manager()

    class Meta:
        verbose_name = "union"
        verbose_name_plural = "unions"
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                # Un partenaire inconnu (NULL) ne viole pas la contrainte.
                condition=~Q(partner1=F("partner2")),
                name="union_partners_distinct",
                violation_error_message="Une personne ne peut pas être sa propre partenaire.",
            ),
            models.UniqueConstraint(
                fields=["gedcom_id"],
                condition=~Q(gedcom_id=""),
                name="union_unique_gedcom_id",
                violation_error_message="Une union porte déjà cet identifiant GEDCOM.",
            ),
        ]

    def __str__(self):
        partners = (self.partner1, self.partner2)
        return " & ".join(str(p) if p else "?" for p in partners)

    def main_event(self, kind):
        """Premier événement de ce type dont l'union est le sujet, comme
        :meth:`Person.main_event`. Sans :meth:`UnionQuerySet.with_main_events`, chaque
        appel fait une requête."""
        return _main_event(self, kind, Event.MAIN_UNION_KINDS)

    @property
    def marriage(self):
        return self.main_event(Event.Kind.MARRIAGE)

    def clean(self):
        """Refuse qu'un enfant de l'union en soit aussi partenaire."""
        super().clean()
        if self.pk is None:
            return
        partner_ids = [pid for pid in (self.partner1_id, self.partner2_id) if pid]
        if partner_ids and self.filiations.filter(child_id__in=partner_ids).exists():
            raise ValidationError(
                "Un enfant de cette union ne peut pas en être partenaire.",
                code="partner_is_child",
            )


class Filiation(models.Model):
    """Le rattachement d'un enfant à l'union dont il est issu.

    Un enfant peut avoir plusieurs filiations (par exemple biologique et
    adoptive), mais une seule par union.
    """

    class Kind(models.TextChoices):
        # Correspond au `PEDI` du GEDCOM (birth, adopted, foster).
        BIOLOGICAL = "biological", "Biologique"
        ADOPTED = "adopted", "Adoptive"
        FOSTER = "foster", "D'accueil"
        OTHER = "other", "Autre"
        UNKNOWN = "unknown", "Inconnue"

    # CASCADE : une filiation n'est qu'un lien. Supprimer l'enfant ou l'union
    # supprime le lien, jamais une autre personne.
    child = models.ForeignKey(
        Person,
        verbose_name="enfant",
        on_delete=models.CASCADE,
        related_name="filiations",
    )
    union = models.ForeignKey(
        Union,
        verbose_name="union",
        on_delete=models.CASCADE,
        related_name="filiations",
    )
    # Biologique par défaut, comme en GEDCOM quand `PEDI` est absent.
    kind = models.CharField("type", max_length=20, choices=Kind, default=Kind.BIOLOGICAL)

    class Meta:
        verbose_name = "filiation"
        verbose_name_plural = "filiations"
        ordering = ["union", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["child", "union"],
                name="filiation_unique_child_union",
                violation_error_message="Cet enfant est déjà rattaché à cette union.",
            ),
        ]

    def __str__(self):
        return f"{self.child}, enfant de {self.union}"

    def clean(self):
        """Refuse qu'un enfant soit partenaire de l'union dont il est issu."""
        super().clean()
        if self.child_id is None or self.union_id is None:
            return
        if self.child_id in (self.union.partner1_id, self.union.partner2_id):
            raise ValidationError(
                {
                    "child": ValidationError(
                        "Un enfant ne peut pas être partenaire de l'union dont il est issu.",
                        code="child_is_partner",
                    )
                }
            )


class PlaceQuerySet(models.QuerySet):
    def with_hierarchy(self):
        """Charge les lieux englobants (jusqu'à trois niveaux au-dessus) dans la même
        requête, pour afficher ``str(place)`` sans requête supplémentaire par niveau."""
        return self.select_related("parent__parent__parent")


class Place(models.Model):
    """Un lieu, éventuellement rangé dans un lieu plus vaste (son ``parent``).

    La hiérarchie suit le ``PLAC`` du GEDCOM, « Commune, Département, Région, Pays » :
    chaque niveau est un lieu, et un événement désigne le niveau le plus précis connu
    (une commune, ou seulement un département). Chaque niveau peut avoir ses propres
    coordonnées, ce qui permet à la carte de se rabattre sur le niveau englobant.
    """

    class Kind(models.TextChoices):
        COUNTRY = "country", "Pays"
        REGION = "region", "Région"
        DEPARTMENT = "department", "Département"
        MUNICIPALITY = "municipality", "Commune"
        LOCALITY = "locality", "Lieu-dit"
        OTHER = "other", "Autre"

    class CoordinatesSource(models.TextChoices):
        # Une coordonnée saisie ou importée n'est jamais remplacée par le géocodage (#12).
        MANUAL = "manual", "Saisie à la main"
        IMPORTED = "imported", "Importée (GEDCOM)"
        GEOCODED = "geocoded", "Géocodée"

    name = models.CharField("nom", max_length=200)
    kind = models.CharField(
        "niveau", max_length=20, choices=Kind, blank=True, help_text="Laisser vide si inconnu."
    )
    # PROTECT : supprimer un département qui contient encore des communes est refusé ;
    # il faut d'abord rattacher ces communes ailleurs.
    parent = models.ForeignKey(
        "self",
        verbose_name="lieu englobant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        help_text="Par exemple le département d'une commune, ou le pays d'une région.",
    )
    # 6 décimales : environ 10 cm, bien assez pour une carte.
    latitude = models.DecimalField(
        "latitude",
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(-90)), MaxValueValidator(Decimal(90))],
    )
    longitude = models.DecimalField(
        "longitude",
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(-180)), MaxValueValidator(Decimal(180))],
    )
    coordinates_source = models.CharField(
        "origine des coordonnées",
        max_length=20,
        choices=CoordinatesSource,
        blank=True,
        help_text="Vide si le lieu n'a pas de coordonnées.",
    )
    # Code officiel de la commune (5 caractères, « 2A »/« 2B » pour la Corse) : il
    # l'identifie sans ambiguïté, là où le nom peut être partagé, ce qui fiabilise le
    # géocodage (#12). Ce n'est pas le code postal, commun à plusieurs communes.
    insee_code = models.CharField(
        "code INSEE",
        max_length=5,
        blank=True,
        validators=[
            RegexValidator(
                r"^(\d{2}|2[AB])\d{3}$",
                "Un code INSEE compte 5 caractères : 5 chiffres, ou 2A/2B suivi de 3 chiffres.",
                code="invalid_insee_code",
            )
        ],
        help_text="Pour une commune française, par exemple « 29019 » pour Brest.",
    )
    notes = models.TextField("notes", blank=True)

    objects = PlaceQuerySet.as_manager()

    class Meta:
        verbose_name = "lieu"
        verbose_name_plural = "lieux"
        ordering = ["name", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(parent=F("pk")),
                name="place_parent_not_self",
                violation_error_message="Un lieu ne peut pas se contenir lui-même.",
            ),
            # Un même nom peut exister dans deux départements, pas deux fois dans le même :
            # l'import GEDCOM retrouve ainsi le lieu existant au lieu d'en créer un double.
            models.UniqueConstraint(
                fields=["parent", "name"],
                name="place_unique_name_in_parent",
                violation_error_message="Ce lieu existe déjà à cet endroit.",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(parent__isnull=True),
                name="place_unique_name_at_top",
                violation_error_message="Ce lieu existe déjà à cet endroit.",
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True, longitude__isnull=True, coordinates_source="")
                | (Q(latitude__isnull=False, longitude__isnull=False) & ~Q(coordinates_source="")),
                name="place_coordinates_complete",
                violation_error_message=(
                    "Latitude, longitude et origine des coordonnées vont ensemble : "
                    "toutes renseignées ou toutes vides."
                ),
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True) | Q(latitude__gte=-90, latitude__lte=90),
                name="place_latitude_range",
                violation_error_message="La latitude doit être comprise entre -90 et 90.",
            ),
            models.CheckConstraint(
                condition=Q(longitude__isnull=True) | Q(longitude__gte=-180, longitude__lte=180),
                name="place_longitude_range",
                violation_error_message="La longitude doit être comprise entre -180 et 180.",
            ),
        ]

    def __str__(self):
        """Le lieu suivi de ses lieux englobants, comme un ``PLAC`` GEDCOM :
        « Brest, Finistère, France ». Voir :meth:`PlaceQuerySet.with_hierarchy`."""
        return ", ".join(place.name for place in self.hierarchy())

    def hierarchy(self):
        """Le lieu puis ses lieux englobants, du plus précis au plus vaste."""
        places, seen, place = [], set(), self
        while place is not None and place.pk not in seen:
            places.append(place)
            if place.pk is not None:
                seen.add(place.pk)
            place = place.parent
        return places

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def can_be_geocoded(self):
        """Vrai si le géocodage (#12) peut écrire les coordonnées : jamais par-dessus une
        saisie à la main ou une coordonnée importée."""
        return self.coordinates_source in ("", self.CoordinatesSource.GEOCODED)

    def clean(self):
        """Refuse une hiérarchie circulaire (un lieu contenu dans l'un de ses sous-lieux)."""
        super().clean()
        place, seen = self.parent, set()
        while place is not None and place.pk not in seen:
            if self.pk is not None and place.pk == self.pk:
                raise ValidationError(
                    {
                        "parent": ValidationError(
                            "Un lieu ne peut pas être contenu dans l'un de ses sous-lieux.",
                            code="place_cycle",
                        )
                    }
                )
            seen.add(place.pk)
            place = place.parent


class EventKind(models.TextChoices):
    """Types d'événements (balise GEDCOM correspondante en commentaire)."""

    BIRTH = "birth", "Naissance"  # BIRT
    BAPTISM = "baptism", "Baptême"  # BAPM, CHR
    DEATH = "death", "Décès"  # DEAT
    BURIAL = "burial", "Inhumation"  # BURI
    OCCUPATION = "occupation", "Profession"  # OCCU
    MARRIAGE_BANNS = "marriage_banns", "Publication des bans"  # MARB
    MARRIAGE_CONTRACT = "marriage_contract", "Contrat de mariage"  # MARC
    MARRIAGE = "marriage", "Mariage"  # MARR
    DIVORCE = "divorce", "Divorce"  # DIV
    RESIDENCE = "residence", "Résidence"  # RESI
    OTHER = "other", "Autre"  # EVEN (son TYPE va dans la description)


# Types qui concernent forcément une personne, ou forcément une union. Les autres
# (résidence, autre) acceptent l'une ou l'autre.
EVENT_PERSON_KINDS = (
    EventKind.BIRTH,
    EventKind.BAPTISM,
    EventKind.DEATH,
    EventKind.BURIAL,
    EventKind.OCCUPATION,
)
EVENT_UNION_KINDS = (
    EventKind.MARRIAGE_BANNS,
    EventKind.MARRIAGE_CONTRACT,
    EventKind.MARRIAGE,
    EventKind.DIVORCE,
)
# Événements principaux d'une personne (voir Person.birth, Person.death…).
EVENT_MAIN_PERSON_KINDS = (EventKind.BIRTH, EventKind.BAPTISM, EventKind.DEATH, EventKind.BURIAL)
# Événement principal d'une union (voir Union.marriage).
EVENT_MAIN_UNION_KINDS = (EventKind.MARRIAGE,)


class Event(models.Model):
    """Un événement de la vie d'une personne ou d'une union.

    Le sujet est soit une personne (naissance, décès…), soit une union (mariage,
    divorce…), jamais les deux : c'est le « principal » de l'événement. Les autres
    personnes présentes (témoins, parrain…) sont des :class:`EventParticipant`.
    """

    Kind = EventKind
    PERSON_KINDS = EVENT_PERSON_KINDS
    UNION_KINDS = EVENT_UNION_KINDS
    MAIN_PERSON_KINDS = EVENT_MAIN_PERSON_KINDS
    MAIN_UNION_KINDS = EVENT_MAIN_UNION_KINDS

    kind = models.CharField("type", max_length=20, choices=Kind)
    description = models.CharField(
        "description",
        max_length=255,
        blank=True,
        help_text="Précision libre : intitulé de la profession, nature de l'événement…",
    )
    date = GenealogicalDateField(
        "date",
        blank=True,
        min_field="date_min",
        max_field="date_max",
        sort_field="date_sort",
        help_text=(
            "En français, par exemple « 3 mars 1901 », « 12/03/1901 », « mars 1901 », "
            "« vers 1850 » (ou « v. 1850 »), « avant 1900 », « après 1820 », "
            "« entre 1820 et 1825 », « de 1820 à 1825 ». "
            "Tout autre texte s'écrit entre parenthèses."
        ),
    )
    # Colonnes dérivées de la date, tenues à jour par le champ : tri et filtre par période.
    date_min = models.DateField("date au plus tôt", null=True, editable=False)
    date_max = models.DateField("date au plus tard", null=True, editable=False)
    date_sort = models.IntegerField("clé de tri de la date", null=True, editable=False)
    # SET_NULL : supprimer un lieu ne supprime pas ses événements, qui perdent leur lieu.
    place = models.ForeignKey(
        Place,
        verbose_name="lieu",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="events",
    )
    # CASCADE : un événement n'a pas de sens sans son sujet. Supprimer une personne
    # supprime ses événements (naissance, décès…), mais pas ceux de ses unions : le
    # mariage reste, avec un partenaire devenu inconnu.
    person = models.ForeignKey(
        Person,
        verbose_name="personne",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="events",
    )
    union = models.ForeignKey(
        Union,
        verbose_name="union",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="events",
    )
    notes = models.TextField("notes", blank=True)

    class Meta:
        verbose_name = "événement"
        verbose_name_plural = "événements"
        ordering = [F("date_sort").asc(nulls_last=True), "pk"]
        indexes = [
            models.Index(fields=["date_sort"], name="event_date_sort_idx"),
            models.Index(fields=["date_min", "date_max"], name="event_date_range_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(person__isnull=False, union__isnull=True)
                | Q(person__isnull=True, union__isnull=False),
                name="event_subject_person_xor_union",
                violation_error_message=(
                    "Un événement concerne soit une personne, soit une union (une seule des deux)."
                ),
            ),
            models.CheckConstraint(
                condition=~Q(kind__in=EVENT_PERSON_KINDS) | Q(person__isnull=False),
                name="event_person_kind_has_person",
                violation_error_message="Ce type d'événement concerne une personne.",
            ),
            models.CheckConstraint(
                condition=~Q(kind__in=EVENT_UNION_KINDS) | Q(union__isnull=False),
                name="event_union_kind_has_union",
                violation_error_message="Ce type d'événement concerne une union.",
            ),
        ]

    def __str__(self):
        """Par exemple « Naissance de Jean DUPONT, 3 mars 1901, Brest »."""
        label = self.get_kind_display()
        if self.description:
            label = (
                self.description
                if self.kind == self.Kind.OTHER
                else f"{label} ({self.description})"
            )
        subject = self.person if self.person_id else self.union
        parts = [f"{label} de {subject}" if subject else label]
        if self.date:
            parts.append(str(self.date))
        if self.place_id:
            parts.append(self.place.name)
        return ", ".join(parts)

    @classmethod
    def date_overlap_q(cls, start=None, end=None):
        """Filtre « l'événement peut avoir eu lieu dans ``[start, end]`` » (voir
        :meth:`GenealogicalDateField.overlap_q`)."""
        return cls._meta.get_field("date").overlap_q(start, end)


class EventParticipant(models.Model):
    """Une personne présente à un événement, autre que son sujet : témoin, parrain…

    Correspond à l'``ASSO`` / ``ROLE`` du GEDCOM.
    """

    class Role(models.TextChoices):
        WITNESS = "witness", "Témoin"
        GODFATHER = "godfather", "Parrain"
        GODMOTHER = "godmother", "Marraine"
        INFORMANT = "informant", "Déclarant"
        OFFICIANT = "officiant", "Officiant"
        OTHER = "other", "Autre"

    # CASCADE des deux côtés : la participation n'est qu'un lien.
    event = models.ForeignKey(
        Event,
        verbose_name="événement",
        on_delete=models.CASCADE,
        related_name="participants",
    )
    person = models.ForeignKey(
        Person,
        verbose_name="personne",
        on_delete=models.CASCADE,
        related_name="event_participations",
    )
    role = models.CharField("rôle", max_length=20, choices=Role)
    description = models.CharField(
        "précision",
        max_length=255,
        blank=True,
        help_text="Par exemple le lien avec le sujet (« oncle de l'époux »).",
    )

    class Meta:
        verbose_name = "participant"
        verbose_name_plural = "participants"
        ordering = ["event", "role", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "person", "role"],
                name="event_participant_unique",
                violation_error_message="Cette personne a déjà ce rôle dans cet événement.",
            ),
        ]

    def __str__(self):
        return f"{self.person}, {self.get_role_display().lower()} ({self.event})"

    def clean(self):
        """Refuse que le sujet de l'événement en soit aussi un participant."""
        super().clean()
        if self.event_id is None or self.person_id is None:
            return
        if self.person_id == self.event.person_id:
            raise ValidationError(
                {
                    "person": ValidationError(
                        "Le sujet de l'événement ne peut pas en être participant.",
                        code="participant_is_subject",
                    )
                }
            )


class Source(models.Model):
    """Une source : registre paroissial, acte d'état civil, recensement, ouvrage…

    Correspond au ``SOUR`` de niveau 0 du GEDCOM. Le dépôt (lieu de conservation) est
    un simple texte : il ne sert qu'à retrouver le document, pas à naviguer.
    """

    title = models.CharField("titre", max_length=255)
    author = models.CharField("auteur", max_length=255, blank=True)
    repository = models.CharField(
        "dépôt",
        max_length=255,
        blank=True,
        help_text="Lieu de conservation, par exemple « Archives départementales du Finistère ».",
    )
    call_number = models.CharField(
        "cote", max_length=100, blank=True, help_text="Par exemple « 3 E 12/4 »."
    )
    url = models.URLField("lien", max_length=500, blank=True)
    notes = models.TextField("notes", blank=True)
    gedcom_id = models.CharField(
        "identifiant GEDCOM",
        max_length=100,
        blank=True,
        help_text="Identifiant de la source dans le fichier GEDCOM importé (ex. « @S1@ »).",
    )

    class Meta:
        verbose_name = "source"
        verbose_name_plural = "sources"
        ordering = ["title", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["gedcom_id"],
                condition=~Q(gedcom_id=""),
                name="source_unique_gedcom_id",
                violation_error_message="Une source porte déjà cet identifiant GEDCOM.",
            ),
        ]

    def __str__(self):
        """Le titre, suivi de l'auteur s'il est connu : « Mémoires (Jean Dupont) »."""
        return f"{self.title} ({self.author})" if self.author else self.title


class Citation(models.Model):
    """Une référence à une source, à l'appui d'un événement, d'une personne ou d'une union.

    Correspond au ``SOUR`` placé sous un ``INDI``, une ``FAM`` ou un événement du GEDCOM,
    avec sa ``PAGE``, son ``DATA``/``TEXT`` et son ``QUAY``. Le sujet est exactement
    un des trois : la citation d'un acte de naissance appuie l'événement « naissance »,
    pas la personne en général.
    """

    class Confidence(models.IntegerChoices):
        # Valeurs du `QUAY` GEDCOM.
        UNRELIABLE = 0, "Peu fiable"
        QUESTIONABLE = 1, "Douteuse"
        SECONDARY = 2, "Preuve indirecte"
        PRIMARY = 3, "Preuve directe"

    # PROTECT : une source encore citée ne peut pas être supprimée, sans quoi toutes
    # les preuves qui s'appuient sur elle disparaîtraient d'un coup, dans tout l'arbre.
    # Il faut d'abord supprimer (ou rattacher ailleurs) ses citations.
    source = models.ForeignKey(
        Source,
        verbose_name="source",
        on_delete=models.PROTECT,
        related_name="citations",
    )
    page = models.CharField(
        "localisation",
        max_length=255,
        blank=True,
        help_text="Où trouver l'information dans la source : page, folio, numéro d'acte…",
    )
    text = models.TextField(
        "détail", blank=True, help_text="Transcription ou résumé du passage cité."
    )
    confidence = models.PositiveSmallIntegerField(
        "confiance",
        choices=Confidence,
        null=True,
        blank=True,
        help_text="Laisser vide si non évaluée.",
    )
    notes = models.TextField("notes", blank=True)
    # CASCADE : une citation n'a pas de sens sans son sujet. Supprimer un événement,
    # une personne ou une union supprime ses citations, jamais la source.
    event = models.ForeignKey(
        Event,
        verbose_name="événement",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="citations",
    )
    person = models.ForeignKey(
        Person,
        verbose_name="personne",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="citations",
    )
    union = models.ForeignKey(
        Union,
        verbose_name="union",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="citations",
    )

    class Meta:
        verbose_name = "citation"
        verbose_name_plural = "citations"
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(event__isnull=False, person__isnull=True, union__isnull=True)
                | Q(event__isnull=True, person__isnull=False, union__isnull=True)
                | Q(event__isnull=True, person__isnull=True, union__isnull=False),
                name="citation_single_subject",
                violation_error_message=(
                    "Une citation concerne soit un événement, soit une personne, soit une "
                    "union (un seul des trois)."
                ),
            ),
            models.CheckConstraint(
                condition=Q(confidence__isnull=True) | Q(confidence__gte=0, confidence__lte=3),
                name="citation_confidence_range",
                violation_error_message="La confiance doit être comprise entre 0 et 3.",
            ),
        ]

    def __str__(self):
        """Par exemple « État civil de Brest, acte 12 (Naissance de Jean DUPONT) »."""
        reference = f"{self.source}, {self.page}" if self.page else str(self.source)
        subject = self.subject
        return f"{reference} ({subject})" if subject else reference

    @property
    def subject(self):
        """L'événement, la personne ou l'union que la citation appuie."""
        if self.event_id:
            return self.event
        if self.person_id:
            return self.person
        if self.union_id:
            return self.union
        return None
