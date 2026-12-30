"""La page « preuves » d'un document (#98) : cocher ce qu'il prouve, créer ce qui manque.

Les lignes proposées sont les événements des personnes du document et de leurs unions, les
unions et les personnes elles-mêmes. Quand l'une a déjà une citation sans document (venue
d'un import, par exemple), on demande si c'est le même acte.
"""

from dataclasses import dataclass

from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import AutocompleteSelect, RelatedFieldWidgetWrapper
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.documents import services
from apps.documents.models import Document
from apps.genealogy.models import Citation, Event, Union

NEW = "new"
# Une personne n'a qu'un événement de ces types : il se coche au lieu d'être recréé.
SINGLE_KINDS = (
    Event.Kind.BIRTH,
    Event.Kind.BAPTISM,
    Event.Kind.DEATH,
    Event.Kind.BURIAL,
)


@dataclass
class Row:
    key: str  # « event-12 », « union-3 », « person-5 »
    subject: dict  # l'argument de add_evidence
    label: str
    candidates: list  # citations de ce sujet sans document
    proven: list  # preuves de ce sujet déjà apportées par ce document

    def __post_init__(self):
        self.check = self.page = self.confidence = self.same = None


def _key(citation):
    for name in ("event", "union", "person"):
        if (pk := getattr(citation, f"{name}_id")) is not None:
            return f"{name}-{pk}"


def _citation_label(citation):
    parts = [f"Oui, le même acte : « {citation.source} »"]
    if citation.page:
        parts.append(citation.page)
    return ", ".join(parts)


def _confidence_field():
    return forms.TypedChoiceField(
        label="confiance",
        required=False,
        coerce=int,
        empty_value=None,
        choices=[("", "Non évaluée"), *Citation.Confidence.choices],
    )


class ProofsForm(forms.Form):
    def __init__(self, document: Document, *args, **kwargs):
        super().__init__(*args, label_suffix="", **kwargs)
        self.document = document
        links = document.person_links.select_related("person")
        self.persons = list({link.person_id: link.person for link in links}.values())
        self.unions = list(
            Union.objects.filter(Q(partner1__in=self.persons) | Q(partner2__in=self.persons))
            .select_related("partner1", "partner2")
            .order_by("pk")
        )
        self.groups = self._groups()
        for _, rows in self.groups:
            for row in rows:
                if not row.proven:
                    self._add_fields(row)

    def _groups(self):
        events = list(
            Event.objects.filter(
                Q(person__in=self.persons) | Q(union__in=self.unions)
            ).select_related("person", "union__partner1", "union__partner2", "place")
        )
        candidates, proven = {}, {}
        citations = Citation.objects.filter(
            Q(event__in=events) | Q(union__in=self.unions) | Q(person__in=self.persons),
            evidence__isnull=True,
        ).select_related("source")
        for citation in citations:
            candidates.setdefault(_key(citation), []).append(citation)
        for evidence in self.document.evidences.select_related("citation"):
            proven.setdefault(_key(evidence.citation), []).append(evidence)

        def row(name, instance, label):
            key = f"{name}-{instance.pk}"
            found = candidates.get(key, []), proven.get(key, [])
            return Row(key, {name: instance}, label, *found)

        def event_label(event):
            label = event.get_kind_display()
            if event.description:
                label += f" ({event.description})"
            details = [str(event.date) if event.date else "", str(event.place or "")]
            return ", ".join([label, *filter(None, details)])

        groups = []
        for person in self.persons:
            rows = [row("event", e, event_label(e)) for e in events if e.person_id == person.pk]
            rows.append(row("person", person, "La personne elle-même (identité, parents…)"))
            groups.append((str(person), rows))
        for union in self.unions:
            rows = [row("event", e, event_label(e)) for e in events if e.union_id == union.pk]
            label = "L'union elle-même (un couple, sans que l'acte le dise marié)"
            rows.append(row("union", union, label))
            groups.append((f"Union : {union}", rows))
        return groups

    def _add_fields(self, row):
        self.fields[f"check-{row.key}"] = forms.BooleanField(label=row.label, required=False)
        row.check = self[f"check-{row.key}"]
        if self.document.is_pdf:
            self.fields[f"page-{row.key}"] = forms.IntegerField(
                label="page", required=False, min_value=1
            )
            row.page = self[f"page-{row.key}"]
        self.fields[f"confidence-{row.key}"] = _confidence_field()
        row.confidence = self[f"confidence-{row.key}"]
        if row.candidates:
            choices = [(str(c.pk), _citation_label(c)) for c in row.candidates]
            self.fields[f"same-{row.key}"] = forms.ChoiceField(
                label="Est-ce le même acte ?",
                required=False,
                widget=forms.RadioSelect,
                choices=[*choices, (NEW, "Non, ajouter une deuxième preuve")],
            )
            row.same = self[f"same-{row.key}"]

    def checked(self):
        """Les lignes cochées : (ligne, page, confiance, citation à rattacher ou ``None``)."""
        for _, rows in self.groups:
            for row in rows:
                if not self.cleaned_data.get(f"check-{row.key}"):
                    continue
                same = self.cleaned_data.get(f"same-{row.key}")
                citation = next((c for c in row.candidates if str(c.pk) == same), None)
                page = self.cleaned_data.get(f"page-{row.key}")
                yield row, page, self.cleaned_data.get(f"confidence-{row.key}"), citation

    def clean(self):
        data = super().clean()
        for _, rows in self.groups:
            for row in rows:
                if not row.candidates or row.proven:
                    continue
                if data.get(f"check-{row.key}") and not data.get(f"same-{row.key}"):
                    self.add_error(f"same-{row.key}", "Dire si c'est le même acte.")
        return data


class NewEventForm(forms.Form):
    """Un événement que le document prouve et qui n'est pas encore saisi."""

    subject = forms.ChoiceField(label="de", required=False)
    kind = forms.ChoiceField(
        label="événement", required=False, choices=[("", "---------"), *Event.Kind.choices]
    )
    description = forms.CharField(
        label="précision (métier…)",
        required=False,
        max_length=Event._meta.get_field("description").max_length,
    )
    date = Event._meta.get_field("date").formfield(required=False, help_text="")
    place = forms.ModelChoiceField(
        Event._meta.get_field("place").related_model.objects.all(),
        label="lieu",
        required=False,
    )
    page = forms.IntegerField(label="page", required=False, min_value=1)
    confidence = _confidence_field()

    def __init__(self, *args, subjects, is_pdf, **kwargs):
        super().__init__(*args, **kwargs)
        self.subjects = subjects
        self.fields["subject"].choices = [
            ("", "---------"),
            *((key, str(instance)) for key, (_, instance) in subjects.items()),
        ]
        field = Event._meta.get_field("place")
        widget = RelatedFieldWidgetWrapper(
            AutocompleteSelect(field, admin.site),
            field.remote_field,
            admin.site,
            can_add_related=True,
        )
        widget.choices = self.fields["place"].choices
        self.fields["place"].widget = widget
        if not is_pdf:
            del self.fields["page"]

    def clean(self):
        data = super().clean()
        if not self.has_changed() or self.errors:
            return data
        if not (data.get("subject") and data.get("kind")):
            raise ValidationError("Choisir l'événement et la personne ou l'union.")
        name, instance = self.subjects[data["subject"]]
        fields = {key: data[key] for key in ("kind", "description", "date", "place")}
        event = Event(**fields, **{name: instance})
        event.full_clean()
        if (
            event.kind in SINGLE_KINDS
            and Event.objects.filter(kind=event.kind, **{name: instance}).exists()
        ):
            raise ValidationError(
                "Cet événement est déjà saisi : le cocher plus haut, ou le corriger sur sa page."
            )
        self.event = event
        return data


class BaseNewEventFormSet(forms.BaseFormSet):
    def clean(self):
        super().clean()
        seen = set()
        for form in self.forms:
            event = getattr(form, "event", None)
            if event is None or event.kind not in SINGLE_KINDS:
                continue
            key = (event.kind, event.person_id, event.union_id)
            if key in seen:
                form.add_error(None, "Cet événement figure deux fois.")
            seen.add(key)


def new_event_formset(proofs: ProofsForm, data=None):
    subjects = {f"person-{p.pk}": ("person", p) for p in proofs.persons}
    subjects |= {f"union-{u.pk}": ("union", u) for u in proofs.unions}
    formset = forms.formset_factory(
        NewEventForm, formset=BaseNewEventFormSet, extra=len(proofs.persons) + 1
    )
    return formset(
        data,
        prefix="new",
        form_kwargs={"subjects": subjects, "is_pdf": proofs.document.is_pdf},
    )


@transaction.atomic
def save_proofs(proofs: ProofsForm, new_events) -> int:
    """Enregistre les preuves cochées et les événements créés ; renvoie leur nombre."""
    document = proofs.document
    checked = list(proofs.checked())
    attached = [row for row in checked if row[3] is not None]
    # Le document ne prend pas la source d'un acte rattaché : les autres preuves du même PDF
    # (une seconde naissance, par exemple) la citeraient alors à tort.
    for _, page, confidence, citation in attached:
        services.attach_citation(
            document, citation, page, confidence=confidence, adopt_source=False
        )
    added = [(row.subject, page, conf) for row, page, conf, citation in checked if citation is None]
    for form in new_events.forms:
        if event := getattr(form, "event", None):
            event.save()
            data = form.cleaned_data
            added.append(({"event": event}, data.get("page"), data["confidence"]))
    for subject, page, confidence in added:
        services.add_evidence(document, page=page, confidence=confidence, **subject)
    return len(attached) + len(added)
