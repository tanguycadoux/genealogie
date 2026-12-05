"""Saisie des données par l'administration de Django, en attendant de vraies vues.

Principes :

- chaque liste charge ses objets liés en un nombre fixe de requêtes, quel que soit le
  nombre de lignes (``get_queryset`` avec ``select_related`` / ``with_main_events`` /
  ``with_hierarchy``) ; même chose pour les listes d'autocomplétion, qui affichent
  ``str(objet)`` ;
- partout où l'on choisit une personne, une union, un lieu, un événement ou une source,
  le choix se fait par autocomplétion (recherche), jamais par une liste déroulante de
  toute la base ;
- les dates généalogiques se saisissent et se réaffichent en français (voir
  :class:`~apps.genealogy.fields.GenealogicalDateFormField`) ;
- les erreurs des ``clean()`` et des contraintes des modèles s'affichent dans le
  formulaire (voir :class:`InlineForm` pour les lignes en ligne).

Ce module n'est importé par personne : Django le découvre lui-même (``autodiscover``).
"""

from django.contrib import admin
from django.db.models import BLANK_CHOICE_DASH, Count
from django.forms import ModelForm
from django.forms.models import InlineForeignKeyField
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from apps.genealogy.models import (
    Citation,
    Event,
    EventParticipant,
    Filiation,
    Person,
    Place,
    Source,
    Union,
)

# Chemins de select_related qui suffisent à afficher str(…) sans requête supplémentaire.
UNION_LABEL = ("partner1", "partner2")
EVENT_LABEL = ("person", "union__partner1", "union__partner2", "place")
CITATION_LABEL = (
    "source",
    "person",
    *(f"union__{path}" for path in UNION_LABEL),
    *(f"event__{path}" for path in EVENT_LABEL),
)


# Lignes en ligne (inlines)


class InlineForm(ModelForm):
    """Formulaire d'une ligne en ligne, qui affiche toutes les erreurs du modèle.

    La clé étrangère vers l'objet principal est un champ caché de la ligne : une erreur
    qu'un ``clean()`` du modèle lui rattache (par exemple « un enfant ne peut pas être
    partenaire de l'union dont il est issu », rattachée à ``child``) ne serait affichée
    nulle part. On la reporte en erreur générale de la ligne.

    Tant que l'objet principal n'est pas enregistré (page d'ajout), sa clé est encore
    vide : les contraintes qui portent sur elle (« une naissance concerne une
    personne ») échoueraient à tort. On ne les vérifie donc qu'une fois l'objet principal
    créé ; c'est sans risque, puisque Django remplit cette clé à l'enregistrement.
    """

    def _parent_fields(self):
        return {
            name: field
            for name, field in self.fields.items()
            if isinstance(field, InlineForeignKeyField)
        }

    def _get_validation_exclusions(self):
        exclude = super()._get_validation_exclusions()
        for name, field in self._parent_fields().items():
            if field.parent_instance.pk is None:
                exclude.add(name)
        return exclude

    def _post_clean(self):
        super()._post_clean()
        for name in self._parent_fields():
            if name in self._errors:
                self.add_error(None, self._errors.pop(name).as_data())


class InlineMixin:
    form = InlineForm
    extra = 0


class PersonEventInline(InlineMixin, admin.TabularInline):
    """Événements dont la personne est le sujet (naissance, décès, profession…)."""

    model = Event
    fk_name = "person"
    fields = ["kind", "date", "place", "description"]
    autocomplete_fields = ["place"]
    show_change_link = True
    verbose_name_plural = "événements (la personne en est le sujet)"
    # Types qui n'ont pas de sens pour une personne (mariage…) : proposés sur l'union.
    allowed_kinds = (*Event.PERSON_KINDS, Event.Kind.RESIDENCE, Event.Kind.OTHER)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("place")

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "kind":
            # Le choix vide reste en tête : une ligne ajoutée puis laissée vide est ignorée.
            kwargs["choices"] = BLANK_CHOICE_DASH + [
                (value, label) for value, label in db_field.choices if value in self.allowed_kinds
            ]
        return super().formfield_for_choice_field(db_field, request, **kwargs)


class UnionEventInline(PersonEventInline):
    """Événements de l'union (mariage, divorce…)."""

    fk_name = "union"
    verbose_name_plural = "événements de l'union"
    allowed_kinds = (*Event.UNION_KINDS, Event.Kind.RESIDENCE, Event.Kind.OTHER)


class PersonFiliationInline(InlineMixin, admin.TabularInline):
    """Filiations où la personne est l'enfant : l'union dont elle est issue."""

    model = Filiation
    fk_name = "child"
    fields = ["union", "kind"]
    autocomplete_fields = ["union"]
    verbose_name = "parents (union dont la personne est issue)"
    verbose_name_plural = "parents (unions dont la personne est issue)"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(*(f"union__{p}" for p in UNION_LABEL))


class UnionFiliationInline(InlineMixin, admin.TabularInline):
    """Les enfants de l'union."""

    model = Filiation
    fk_name = "union"
    fields = ["child", "kind"]
    autocomplete_fields = ["child"]
    verbose_name = "enfant"
    verbose_name_plural = "enfants"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("child")


class CitationInline(InlineMixin, admin.StackedInline):
    """Citations qui appuient l'objet principal (personne, union ou événement)."""

    model = Citation
    fields = [("source", "page", "confidence"), "text", "notes"]
    autocomplete_fields = ["source"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("source")


class ParticipantInline(InlineMixin, admin.TabularInline):
    """Personnes présentes à l'événement, autres que son sujet : témoins, parrain…"""

    model = EventParticipant
    fields = ["person", "role", "description"]
    autocomplete_fields = ["person"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("person")


# Personnes


def _main_date(person, main_kind, fallback_kind, fallback_label):
    """Date de l'événement principal, sinon celle de l'événement de repli, préfixée."""
    event = person.main_event(main_kind)
    if event is not None and event.date:
        return str(event.date)
    event = person.main_event(fallback_kind)
    if event is not None and event.date:
        return f"{fallback_label} {event.date}"
    return ""


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ["surname", "given_names", "sex", "birth_date", "death_date"]
    list_display_links = ["surname", "given_names"]
    list_filter = ["sex"]
    search_fields = ["surname", "given_names", "gedcom_id"]
    fields = [("surname", "given_names"), "sex", "unions", "notes", "gedcom_id"]
    readonly_fields = ["unions"]
    inlines = [PersonEventInline, PersonFiliationInline, CitationInline]

    def get_queryset(self, request):
        return super().get_queryset(request).with_main_events()

    @admin.display(description="naissance")
    def birth_date(self, person):
        return _main_date(person, Event.Kind.BIRTH, Event.Kind.BAPTISM, "bapt.")

    @admin.display(description="décès")
    def death_date(self, person):
        return _main_date(person, Event.Kind.DEATH, Event.Kind.BURIAL, "inh.")

    @admin.display(description="unions")
    def unions(self, person):
        """Liens vers les unions de la personne, et vers l'ajout d'une nouvelle union."""
        if person.pk is None:
            return "Enregistrer la personne pour lui ajouter une union."
        unions = Union.objects.filter(partner1=person) | Union.objects.filter(partner2=person)
        links = format_html_join(
            ", ",
            '<a href="{}">{}</a>',
            (
                (reverse("admin:genealogy_union_change", args=[union.pk]), union)
                for union in unions.select_related(*UNION_LABEL)
            ),
        )
        add_url = reverse("admin:genealogy_union_add") + f"?partner1={person.pk}"
        add_link = format_html('<a href="{}">ajouter une union</a>', add_url)
        return format_html("{} ({})", links, add_link) if links else add_link


# Unions


@admin.register(Union)
class UnionAdmin(admin.ModelAdmin):
    list_display = ["partner1", "partner2", "kind"]
    list_filter = ["kind"]
    search_fields = [
        "partner1__surname",
        "partner1__given_names",
        "partner2__surname",
        "partner2__given_names",
        "gedcom_id",
    ]
    fields = [("partner1", "partner2"), "kind", "notes", "gedcom_id"]
    autocomplete_fields = ["partner1", "partner2"]
    inlines = [UnionFiliationInline, UnionEventInline, CitationInline]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(*UNION_LABEL)


# Lieux


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ["__str__", "kind", "insee_code", "latitude", "longitude", "coordinates_source"]
    list_filter = ["kind", "coordinates_source"]
    # Chaque mot doit se trouver dans le nom du lieu ou de son lieu englobant :
    # « Brest Finistère » retrouve la bonne commune.
    # « =insee_code » : un code se cherche en entier (« 29019 »).
    search_fields = ["name", "parent__name", "=insee_code"]
    autocomplete_fields = ["parent"]
    fieldsets = [
        (None, {"fields": ["name", "kind", "parent", "insee_code", "notes"]}),
        (
            "Coordonnées",
            {
                "fields": [("latitude", "longitude"), "coordinates_source"],
                "description": (
                    "En degrés décimaux (par exemple 48.390394 et -4.486076 pour Brest). "
                    "Latitude, longitude et origine vont ensemble : toutes renseignées ou "
                    "toutes vides."
                ),
            },
        ),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).with_hierarchy()


# Événements


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["kind", "subject", "date_display", "place_display", "description"]
    list_display_links = ["kind", "subject"]
    list_filter = ["kind"]
    search_fields = [
        "description",
        "person__surname",
        "person__given_names",
        "union__partner1__surname",
        "union__partner1__given_names",
        "union__partner2__surname",
        "union__partner2__given_names",
        "place__name",
    ]
    fieldsets = [
        (None, {"fields": ["kind", "description", "date", "place"]}),
        (
            "Sujet",
            {
                "fields": ["person", "union"],
                "description": (
                    "Une personne (naissance, décès…) ou une union (mariage, divorce…), "
                    "pas les deux."
                ),
            },
        ),
        (None, {"fields": ["notes"]}),
    ]
    autocomplete_fields = ["place", "person", "union"]
    inlines = [ParticipantInline, CitationInline]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related(*EVENT_LABEL, "place__parent__parent__parent")
        )

    @admin.display(description="sujet")
    def subject(self, event):
        return event.person or event.union

    @admin.display(description="date", ordering="date_sort")
    def date_display(self, event):
        return str(event.date) if event.date else ""

    @admin.display(description="lieu", ordering="place__name")
    def place_display(self, event):
        return str(event.place) if event.place else ""


# Sources et citations


def _citations_link(source):
    if source.pk is None:
        return "Aucune pour l'instant."
    url = reverse("admin:genealogy_citation_changelist") + f"?source__id__exact={source.pk}"
    count = source.citation_count
    label = f"{count} citation{'s' if count > 1 else ''}"
    return format_html('<a href="{}">{}</a>', url, label)


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "repository", "call_number", "citations"]
    search_fields = ["title", "author", "repository", "call_number"]
    # Avec l'agrégat (nombre de citations), le tri du modèle ne s'applique plus.
    ordering = Source._meta.ordering
    fields = [
        "title",
        "author",
        ("repository", "call_number"),
        "url",
        "citations",
        "notes",
        "gedcom_id",
    ]
    readonly_fields = ["citations"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(citation_count=Count("citations"))

    @admin.display(description="citations", ordering="citation_count")
    def citations(self, source):
        return _citations_link(source)


@admin.register(Citation)
class CitationAdmin(admin.ModelAdmin):
    list_display = ["source", "page", "subject", "confidence"]
    list_display_links = ["source", "page"]
    list_filter = ["confidence"]
    search_fields = ["source__title", "page", "text"]
    fieldsets = [
        (None, {"fields": ["source", "page", "confidence", "text", "notes"]}),
        (
            "Sujet",
            {
                "fields": ["event", "person", "union"],
                "description": (
                    "Ce que la citation appuie : un événement (de préférence, par exemple "
                    "la naissance pour un acte de naissance), une personne ou une union. "
                    "Un seul des trois."
                ),
            },
        ),
    ]
    autocomplete_fields = ["source", "event", "person", "union"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(*CITATION_LABEL)

    @admin.display(description="sujet")
    def subject(self, citation):
        return citation.subject
