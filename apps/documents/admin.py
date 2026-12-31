"""Saisie des documents, et liste des documents sur la saisie des personnes et événements.

Le domaine ne connaît pas les documents : comme pour le géocodage des lieux, c'est cette
application qui étend ses pages d'administration.

Sur un document, les preuves se saisissent sans passer par les sources ni les citations :
la page « preuves » (:mod:`apps.documents.forms`) propose ce que ses personnes ont à
prouver. Le fichier n'est jamais lié par son URL de stockage (qui n'est pas servie), mais par
la vue ``core:document_file``.
"""

import logging

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Q
from django.forms.models import BaseInlineFormSet
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from apps.documents import assemble, files, services
from apps.documents.forms import ProofsForm, new_event_formset, save_proofs
from apps.documents.models import Document, DocumentPerson, Evidence
from apps.genealogy.admin import (
    CITATION_LABEL,
    EventAdmin,
    InlineForm,
    PersonAdmin,
    SourceAdmin,
)
from apps.genealogy.models import Event, Person, Source

logger = logging.getLogger(__name__)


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


class FilesInput(forms.FileInput):
    """Un champ qui laisse choisir plusieurs fichiers, et les donne en liste."""

    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        # ``None`` quand rien n'est choisi : le document garde alors son fichier.
        return super().value_from_datadict(data, files, name) or None


class DocumentFileField(forms.FileField):
    """Un fichier, ou plusieurs images réunies en un PDF (:mod:`apps.documents.assemble`)."""

    widget = FilesInput

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.help_text = (
            "PDF, JPEG, PNG ou WebP. Pour un acte sur plusieurs pages, choisir ensemble ses "
            "images (Ctrl + clic) : elles sont réunies en un PDF, dans l'ordre de leurs noms."
        )

    def clean(self, data, initial=None):
        if isinstance(data, list):
            data = data[0] if len(data) == 1 else _combine(data)
        return super().clean(data, initial)


def _combine(uploads):
    """Le PDF qui réunit plusieurs images envoyées, rangées par leurs noms."""
    limit = settings.DOCUMENT_MAX_SIZE_MB
    if sum(upload.size for upload in uploads) > limit * 1024 * 1024:
        raise ValidationError(f"Fichiers trop lourds : {limit} Mo au maximum en tout.")
    if any(files.detect_extension(upload) not in ("jpg", "png", "webp") for upload in uploads):
        raise ValidationError(
            "Plusieurs fichiers : seules des images (JPEG, PNG, WebP) se réunissent en un PDF."
        )
    ordered = sorted(uploads, key=lambda upload: assemble.page_order(upload.name))
    try:
        content = assemble.images_to_pdf(ordered)
    except Exception as error:  # Pillow et PDFium lèvent des erreurs très diverses
        logger.warning("Images non réunies en PDF", exc_info=True)
        raise ValidationError("Une des images est illisible : aucun PDF n'est créé.") from error
    return SimpleUploadedFile("document.pdf", content, "application/pdf")


class DocumentForm(forms.ModelForm):
    """Le document et, dans les mêmes champs, où trouver l'original (dépôt, cote, lien).

    Ces trois valeurs sont celles de sa source, que l'on n'a ainsi pas à connaître : elle
    est créée au besoin (:func:`services.set_reference`).
    """

    repository = Source._meta.get_field("repository").formfield()
    call_number = Source._meta.get_field("call_number").formfield()
    url = Source._meta.get_field("url").formfield(
        help_text="Page du dépôt en ligne où l'acte se consulte."
    )

    class Meta:
        # FileInput et non ClearableFileInput, qui lierait l'URL de stockage, non servie.
        field_classes = {"file": DocumentFileField}
        widgets = {"file": FilesInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        source = self.instance.source
        if source is None or "repository" not in self.fields:
            return
        for name in services.REFERENCE_FIELDS:
            self.initial.setdefault(name, getattr(source, name))
        others = source.documents.exclude(pk=self.instance.pk).count()
        if others:
            self.fields["repository"].help_text += (
                f" Dépôt, cote et lien sont partagés avec {others} autre(s) document(s) :"
                " les modifier ici les modifie partout."
            )

    def reference(self):
        """Les valeurs modifiées parmi dépôt, cote et lien."""
        return {
            name: self.cleaned_data[name]
            for name in services.REFERENCE_FIELDS
            if name in self.changed_data
        }

    def clean(self):
        data = super().clean()
        source = data.get("source")
        # Une source que l'on vient de choisir garde ses valeurs : ne pas les écraser.
        if source is not None and "source" in self.changed_data:
            for name in services.REFERENCE_FIELDS:
                known, typed = getattr(source, name), data.get(name)
                if name in self.changed_data and typed and known and typed != known:
                    self.add_error(name, f"La source choisie indique déjà « {known} ».")
        return data


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    form = DocumentForm
    change_form_template = "documents/document_change_form.html"
    list_display = ["thumbnail", "title", "kind", "date_display", "call_number"]
    list_display_links = ["thumbnail", "title"]
    list_filter = ["kind"]
    list_select_related = ["source"]
    search_fields = [
        "title",
        "person_links__person__surname",
        "person_links__person__given_names",
    ]
    fieldsets = [
        (None, {"fields": ["file", "preview", "title", "kind", "date"]}),
        ("Où trouver l'original", {"fields": ["repository", "call_number", "url"]}),
        (
            "Description et transcription",
            {"classes": ["collapse"], "fields": ["description", "transcription"]},
        ),
        (
            "Rattacher à une source existante",
            {
                "classes": ["collapse"],
                "fields": ["source"],
                "description": "Inutile en général : la source est créée d'après le document. "
                "Utile quand plusieurs fichiers viennent du même registre, ou quand l'acte "
                "est déjà cité par un import GEDCOM.",
            },
        ),
        (
            "Illustration (sans valeur de preuve)",
            {"classes": ["collapse"], "fields": ["events", "unions"]},
        ),
    ]
    readonly_fields = ["preview"]
    autocomplete_fields = ["source", "events", "unions"]
    inlines = [DocumentPersonInline, EvidenceInline]

    @admin.display(description="aperçu")
    def thumbnail(self, document):
        url = reverse("core:document_thumbnail", args=[document.pk])
        return format_html('<img src="{}" alt="" style="max-height: 60px; max-width: 60px">', url)

    @admin.display(description="cote", ordering="source__call_number")
    def call_number(self, document):
        return document.source.call_number if document.source else ""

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
                "unlinked": services.unlinked_citations(document),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        services.set_reference(obj, form.reference(), previous_title=form.initial.get("title"))
        super().save_model(request, obj, form, change)

    def response_add(self, request, obj, post_url_continue=None):
        # Un nouveau document avec ses personnes : on passe à ce qu'il prouve.
        if "_save" in request.POST and "_popup" not in request.POST and obj.person_links.exists():
            self.message_user(
                request, f"« {obj} » est enregistré. Cocher ce qu'il prouve.", messages.SUCCESS
            )
            return redirect("admin:documents_document_proofs", obj.pk)
        return super().response_add(request, obj, post_url_continue)

    def proofs_view(self, request, object_id):
        """La page « preuves » : ce que le document prouve, parmi ses personnes."""
        document = get_object_or_404(Document.objects.select_related("source"), pk=object_id)
        if not self.has_change_permission(request, document):
            raise PermissionDenied
        data = request.POST if request.method == "POST" else None
        form = ProofsForm(document, data)
        events = new_event_formset(form, data)
        if data is not None and all([form.is_valid(), events.is_valid()]):
            count = save_proofs(form, events)
            self.message_user(request, f"{count} preuve(s) ajoutée(s).", messages.SUCCESS)
            return redirect("admin:documents_document_change", document.pk)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Ce que prouve « {document} »",
            "opts": self.opts,
            "original": document,
            "form": form,
            "events": events,
            "media": self.media + form.media + events.media,
        }
        return TemplateResponse(request, "documents/proofs.html", context)

    def get_urls(self):
        return [
            path(
                "<path:object_id>/preuves/",
                self.admin_site.admin_view(self.proofs_view),
                name="documents_document_proofs",
            ),
            path(
                "<path:object_id>/relier/",
                self.admin_site.admin_view(self.link_view),
                name="documents_document_link",
            ),
            path(
                "<path:object_id>/participants/",
                self.admin_site.admin_view(self.participants_view),
                name="documents_document_participants",
            ),
            *super().get_urls(),
        ]

    def link_view(self, request, object_id):
        """Bouton « Relier à ce document » : POST seulement, puis retour au document."""
        document = get_object_or_404(Document, pk=object_id)
        if request.method == "POST" and self.has_change_permission(request, document):
            chosen = set(request.POST.getlist("citation"))
            count = 0
            # Seules les citations proposées : une autre envoyée à la main est ignorée.
            for citation in services.unlinked_citations(document):
                if str(citation.pk) in chosen:
                    services.attach_citation(document, citation, adopt_source=False)
                    count += 1
            self.message_user(request, f"{count} preuve(s) reliée(s).", messages.SUCCESS)
        return redirect("admin:documents_document_change", document.pk)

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
admin.site.unregister(Source)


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


@admin.register(Source)
class DocumentsSourceAdmin(SourceAdmin):
    actions = [*(SourceAdmin.actions or ()), "merge_selected"]

    @admin.action(
        description="Fusionner les sources sélectionnées (même acte)",
        permissions=["change", "delete"],
    )
    def merge_selected(self, request, queryset):
        """Demande laquelle garder, puis y réunit les autres."""
        sources = list(queryset.order_by("pk"))
        if len(sources) < 2:
            self.message_user(request, "Sélectionner au moins deux sources.", messages.WARNING)
            return None
        target = next((s for s in sources if str(s.pk) == request.POST.get("target")), None)
        if target is not None:
            services.merge_sources(target, sources)
            self.message_user(
                request, f"{len(sources)} sources réunies dans « {target} ».", messages.SUCCESS
            )
            return None
        context = {
            **self.admin_site.each_context(request),
            "title": "Fusionner des sources",
            "opts": self.opts,
            "sources": sources,
            "action_checkbox_name": ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, "documents/merge_sources.html", context)
