"""Saisie des documents, et liste des documents sur la saisie des personnes et événements.

Le domaine ne connaît pas les documents : comme pour le géocodage des lieux, c'est cette
application qui étend ses pages d'administration.

Sur un document, les preuves se saisissent sans passer par les sources ni les citations :
on choisit ce que le document prouve et la page, et :func:`services.add_evidence` fait le
reste. Le fichier n'est jamais lié par son URL de stockage (qui n'est pas servie), mais par
la vue ``core:document_file``.
"""

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import AutocompleteSelect
from django.db.models import Q
from django.forms.models import BaseInlineFormSet
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from apps.documents import services
from apps.documents.models import Document, DocumentPerson, Evidence
from apps.genealogy.admin import CITATION_LABEL, EventAdmin, InlineForm, PersonAdmin
from apps.genealogy.models import Citation, Event, Person, Union

SUBJECTS = ("event", "union", "person")


def _document_link(document):
    url = reverse("admin:documents_document_change", args=[document.pk])
    return format_html('<a href="{}">{}</a>', url, document)


class DocumentPersonInline(admin.TabularInline):
    model = DocumentPerson
    form = InlineForm
    extra = 0
    fields = ["person", "role"]
    autocomplete_fields = ["person"]
    verbose_name = "personne"
    verbose_name_plural = "personnes qui figurent sur le document"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("person")


class EvidenceFormSet(BaseInlineFormSet):
    def delete_existing(self, obj, commit=True):
        if commit:
            services.remove_evidence(obj)


class EvidenceInline(admin.TabularInline):
    """Les preuves existantes : leur page se corrige, ou on les retire."""

    model = Evidence
    formset = EvidenceFormSet
    form = InlineForm
    extra = 0
    fields = ["subject", "page"]
    readonly_fields = ["subject"]
    verbose_name_plural = "ce que le document prouve (« Supprimer » retire la preuve)"

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related(*(f"citation__{path}" for path in CITATION_LABEL))
        )

    @admin.display(description="prouve")
    def subject(self, evidence):
        return evidence.citation.subject


def _subject_field(name, model, label):
    # L'autocomplétion de l'administration, sur la clé étrangère correspondante de Citation.
    widget = AutocompleteSelect(Citation._meta.get_field(name), admin.site)
    return forms.ModelChoiceField(model.objects.all(), label=label, required=False, widget=widget)


class NewEvidenceForm(InlineForm):
    event = _subject_field("event", Event, "événement")
    union = _subject_field("union", Union, "ou union")
    person = _subject_field("person", Person, "ou personne")
    confidence = forms.TypedChoiceField(
        label="confiance",
        required=False,
        coerce=int,
        empty_value=None,
        choices=[("", "---------"), *Citation.Confidence.choices],
    )

    class Meta:
        model = Evidence
        fields = ["page"]

    def clean(self):
        data = super().clean()
        if sum(bool(data.get(name)) for name in SUBJECTS) != 1:
            raise forms.ValidationError("Choisir un événement, une union ou une personne.")
        return data


class NewEvidenceFormSet(BaseInlineFormSet):
    def clean(self):
        """Refuse de prouver deux fois la même chose à la même page."""
        super().clean()
        seen = set()
        for form in self.forms:
            data = getattr(form, "cleaned_data", {})
            subject = {name: data[name] for name in SUBJECTS if data.get(name)}
            if len(subject) != 1 or data.get("DELETE"):
                continue
            page = data.get("page")
            key = (*((name, value.pk) for name, value in subject.items()), page)
            if page is not None and not self.instance.is_pdf:
                form.add_error("page", "Seul un PDF a des pages.")
                continue
            exists = self.instance.pk is not None and Evidence.objects.filter(
                document=self.instance,
                page=page,
                **{f"citation__{name}": value for name, value in subject.items()},
            )
            if key in seen or (exists and exists.exists()):
                form.add_error(None, "Cette preuve est déjà enregistrée.")
            seen.add(key)

    def save_new(self, form, commit=True):
        data = form.cleaned_data
        return services.add_evidence(
            self.instance,
            page=data["page"],
            confidence=data["confidence"],
            **{name: data[name] for name in SUBJECTS},
        )


class NewEvidenceInline(admin.TabularInline):
    """Ajout de preuves : ce que le document prouve et la page."""

    model = Evidence
    form = NewEvidenceForm
    formset = NewEvidenceFormSet
    extra = 0
    fields = ["event", "union", "person", "page", "confidence"]
    verbose_name = "nouvelle preuve"
    verbose_name_plural = "ajouter des preuves (un seul sujet par ligne)"

    def get_queryset(self, request):
        return super().get_queryset(request).none()

    def has_change_permission(self, request, obj=None):
        return self.has_add_permission(request, obj)


class DocumentForm(forms.ModelForm):
    class Meta:
        # FileInput et non ClearableFileInput, qui lierait l'URL de stockage, non servie.
        widgets = {"file": forms.FileInput}


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    form = DocumentForm
    change_form_template = "documents/document_change_form.html"
    list_display = ["thumbnail", "title", "kind", "date_display", "source"]
    list_display_links = ["thumbnail", "title"]
    list_filter = ["kind"]
    list_select_related = ["source"]
    search_fields = [
        "title",
        "person_links__person__surname",
        "person_links__person__given_names",
    ]
    fields = [
        "file",
        "preview",
        "title",
        "kind",
        "date",
        "source",
        "description",
        "transcription",
        "events",
        "unions",
    ]
    readonly_fields = ["preview"]
    autocomplete_fields = ["source", "events", "unions"]
    # Les personnes d'abord : une preuve n'ajoute que celles qui manquent encore.
    inlines = [DocumentPersonInline, EvidenceInline, NewEvidenceInline]

    @admin.display(description="aperçu")
    def thumbnail(self, document):
        url = reverse("core:document_thumbnail", args=[document.pk])
        return format_html('<img src="{}" alt="" style="max-height: 60px; max-width: 60px">', url)

    @admin.display(description="date", ordering="date_sort")
    def date_display(self, document):
        return str(document.date) if document.date else ""

    @admin.display(description="aperçu")
    def preview(self, document):
        if document.pk is None:
            return "Visible après l'enregistrement."
        url = reverse("core:document_file", args=[document.pk])
        link = format_html('<p><a href="{}" target="_blank">Ouvrir le fichier</a></p>', url)
        if document.is_pdf:
            viewer = format_html(
                '<iframe src="{}" title="{}" width="600" height="500"></iframe>',
                url,
                document.title,
            )
        else:
            viewer = format_html(
                '<img src="{}" alt="{}" style="max-width: 100%; max-height: 500px">',
                url,
                document.title,
            )
        return format_html("{}{}", viewer, link)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        document = self.get_object(request, object_id)
        if document is not None and self.has_change_permission(request, document):
            extra_context = {
                **(extra_context or {}),
                "participants": services.participants_to_add(document),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        return [
            path(
                "<path:object_id>/participants/",
                self.admin_site.admin_view(self.participants_view),
                name="documents_document_participants",
            ),
            *super().get_urls(),
        ]

    def participants_view(self, request, object_id):
        """Bouton « Ajouter les participants » : POST seulement, puis retour au document."""
        document = get_object_or_404(Document, pk=object_id)
        if request.method == "POST" and self.has_change_permission(request, document):
            count = services.add_participants(document)
            self.message_user(request, f"{count} personne(s) ajoutée(s).", messages.SUCCESS)
        return redirect("admin:documents_document_change", document.pk)


def _documents_list(documents):
    if not documents:
        return "Aucun."
    return format_html_join(", ", "{}", ((_document_link(d),) for d in documents))


admin.site.unregister(Person)
admin.site.unregister(Event)


@admin.register(Person)
class DocumentsPersonAdmin(PersonAdmin):
    fields = [*PersonAdmin.fields, "linked_documents"]
    readonly_fields = [*PersonAdmin.readonly_fields, "linked_documents"]

    @admin.display(description="documents")
    def linked_documents(self, person):
        if person.pk is None:
            return "Aucun."
        return _documents_list([item.document for item in services.person_documents(person)])


@admin.register(Event)
class DocumentsEventAdmin(EventAdmin):
    fieldsets = [*EventAdmin.fieldsets, ("Documents", {"fields": ["linked_documents"]})]
    readonly_fields = [*EventAdmin.readonly_fields, "linked_documents"]

    @admin.display(description="documents")
    def linked_documents(self, event):
        if event.pk is None:
            return "Aucun."
        found = Document.objects.filter(
            Q(events=event) | Q(evidences__citation__event=event)
        ).distinct()
        return _documents_list(list(found))
