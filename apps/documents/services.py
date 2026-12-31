"""Porte d'entrée des documents : ajouter des preuves et lire les liens avec l'arbre.

Les lectures font un nombre de requêtes fixe, quel que soit le nombre de liens.
"""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import Count, Q

from apps.documents.models import Document, DocumentPerson, Evidence
from apps.genealogy.models import Citation, Event, EventParticipant, Person, Source, Union

_UNION = ("union__partner1", "union__partner2")
_SUBJECT = (
    "citation__person",
    *(f"citation__{path}" for path in _UNION),
    "citation__event__person",
    "citation__event__place",
    *(f"citation__event__{path}" for path in _UNION),
)


# Où trouver l'original : des champs de la source, saisis sur le document.
REFERENCE_FIELDS = ("repository", "call_number", "url")


@dataclass(frozen=True)
class PersonDocument:
    document: Document
    roles: tuple[str, ...]  # valeurs de DocumentPerson.Role


def set_reference(
    document: Document, values: dict[str, str], *, previous_title: str | None = None
) -> None:
    """Porte sur la source du document les valeurs de ``REFERENCE_FIELDS`` modifiées.

    Sans source, en crée une d'après le titre s'il y a quelque chose à y noter. Une source
    qui portait le titre du document (``previous_title``) et ne sert qu'à lui le suit quand
    il change. Le document lui-même reste à enregistrer.
    """
    source = document.source
    if source is None:
        if any(values.values()):
            document.source = Source.objects.create(title=document.title, **values)
        return
    changes = dict(values)
    renamed = previous_title not in (None, document.title) and source.title == previous_title
    if renamed and not source.documents.exclude(pk=document.pk).exists():
        changes["title"] = document.title
    if changes:
        for name, value in changes.items():
            setattr(source, name, value)
        source.save(update_fields=list(changes))


def add_evidence(
    document: Document,
    *,
    event: Event | None = None,
    union: Union | None = None,
    person: Person | None = None,
    page: int | None = None,
    confidence: int | None = None,
) -> Evidence:
    """« Ce document, page ``page``, prouve ``event`` » (ou ``union``, ou ``person``).

    Crée la citation avec la source du document, elle-même créée d'après son titre s'il
    n'en a pas. Une citation de ce sujet par cette source encore sans document (venue d'un
    import GEDCOM, par exemple) est reprise. Les personnes concernées sont ajoutées au
    document. Lève ``ValidationError`` sans rien enregistrer.
    """
    subject = {"event": event, "union": union, "person": person}
    if sum(value is not None for value in subject.values()) != 1:
        raise ValueError("Donner un seul sujet : event, union ou person.")
    previous_source = document.source
    try:
        with transaction.atomic():
            if document.source is None:
                document.source = Source.objects.create(title=document.title)
                document.save(update_fields=["source"])
            citation = (
                Citation.objects.filter(source=document.source, evidence__isnull=True, **subject)
                .order_by("pk")
                .first()
            )
            created = citation is None
            if created:
                citation = Citation(source=document.source, confidence=confidence, **subject)
                citation.full_clean()
                citation.save()
            elif confidence is not None:
                citation.confidence = confidence
                citation.full_clean()
                citation.save(update_fields=["confidence"])
            return _link(document, citation, page, created=created)
    except Exception:
        document.source = previous_source  # la transaction annulée l'a aussi annulée en base
        raise


def attach_citation(
    document: Document,
    citation: Citation,
    page: int | None = None,
    *,
    confidence: int | None = None,
    adopt_source: bool = True,
) -> Evidence:
    """Donne un document à une citation existante, qui garde sa source.

    Un document sans source prend celle de la citation, sauf si ``adopt_source`` est faux.
    La confiance de la citation ne change que si ``confidence`` est donnée.
    """
    previous_source = document.source
    try:
        with transaction.atomic():
            if adopt_source and document.source is None:
                document.source = citation.source
                document.save(update_fields=["source"])
            if confidence is not None:
                citation.confidence = confidence
                citation.full_clean()
                citation.save(update_fields=["confidence"])
            return _link(document, citation, page)
    except Exception:
        document.source = previous_source
        raise


def unlinked_citations(
    document: Document, evidences: list[Evidence] | None = None
) -> list[Citation]:
    """Les citations qui viennent sans doute de ce document mais ne lui sont pas reliées.

    Saisies hors de sa page « preuves » (sur un événement, par exemple) : même source que
    le document ou que l'une de ses preuves, sujet lié à ses personnes, pas encore prouvé
    par lui. Une source peut couvrir plusieurs actes (un registre) : c'est à l'utilisateur
    de dire lesquelles relier. ``evidences`` : celles du document, si déjà chargées.
    Nombre de requêtes fixe.
    """
    if evidences is None:
        evidences = list(document.evidences.select_related("citation"))
    sources = {e.citation.source_id for e in evidences} | {document.source_id}
    sources.discard(None)
    if not sources:
        return []
    persons = document.person_links.values("person")
    unions = Union.objects.filter(Q(partner1__in=persons) | Q(partner2__in=persons))
    citations = (
        Citation.objects.filter(source__in=sources, evidence__isnull=True)
        .filter(
            Q(person__in=persons)
            | Q(union__in=unions)
            | Q(event__person__in=persons)
            | Q(event__union__in=unions)
        )
        .select_related(*(path.removeprefix("citation__") for path in _SUBJECT))
        .order_by("pk")
    )

    def subject(citation):
        return citation.event_id, citation.union_id, citation.person_id

    proven = {subject(e.citation) for e in evidences}
    return [citation for citation in citations if subject(citation) not in proven]


def remove_evidence(evidence: Evidence) -> None:
    """Retire une preuve : « ce document ne prouve plus cela ».

    Une citation créée par la preuve est supprimée avec elle, sauf si elle porte depuis autre
    chose (localisation, détail ou notes). Les autres restent, sans document.
    """
    with transaction.atomic():
        citation = evidence.citation
        evidence.delete()
        if evidence.created_citation and _is_bare(citation):
            citation.delete()


def _is_bare(citation: Citation) -> bool:
    return not (citation.page or citation.text or citation.notes)


@transaction.atomic
def merge_sources(target: Source, others: list[Source]) -> None:
    """Réunit dans ``target`` des sources qui désignent la même chose (le même acte).

    Leurs citations et leurs documents passent à ``target``, qui complète ses champs vides
    et recueille leurs notes ; une citation devenue un doublon vide est supprimée.
    """
    others = [source for source in others if source.pk != target.pk]
    Citation.objects.filter(source__in=others).update(source=target)
    Document.objects.filter(source__in=others).update(source=target)
    for name in ("title", "author", "repository", "call_number", "url", "gedcom_id"):
        if not getattr(target, name):
            found = next((getattr(o, name) for o in others if getattr(o, name)), "")
            setattr(target, name, found)
    target.notes = "\n\n".join(
        dict.fromkeys(source.notes for source in [target, *others] if source.notes)
    )
    Source.objects.filter(pk__in=[source.pk for source in others]).delete()
    target.save()
    citations = target.citations.select_related("evidence").order_by("pk")
    # Gardées d'abord : celles qui disent quelque chose ou ont un document.
    kept = set()
    for citation in sorted(
        citations,
        key=lambda c: _is_bare(c) and c.confidence is None and not hasattr(c, "evidence"),
    ):
        subject = (citation.event_id, citation.person_id, citation.union_id)
        empty = _is_bare(citation) and citation.confidence is None
        if subject in kept and empty and not hasattr(citation, "evidence"):
            citation.delete()
        kept.add(subject)


def participants_to_add(document: Document) -> list[EventParticipant]:
    """Les participants des événements du document (illustrés ou prouvés) qui n'y
    figurent pas encore, une fois chacun."""
    events = Event.objects.filter(Q(documents=document) | Q(citations__evidence__document=document))
    participants = (
        EventParticipant.objects.filter(event__in=events)
        .exclude(person__in=document.person_links.values("person"))
        .select_related("person")
        .order_by("pk")
    )
    return list({participant.person_id: participant for participant in participants}.values())


def add_participants(document: Document) -> int:
    """Ajoute au document les participants de ses événements ; renvoie leur nombre."""
    witness = EventParticipant.Role.WITNESS
    links = DocumentPerson.objects.bulk_create(
        DocumentPerson(
            document=document,
            person=participant.person,
            role=DocumentPerson.Role.WITNESS
            if participant.role == witness
            else DocumentPerson.Role.MENTIONED,
        )
        for participant in participants_to_add(document)
    )
    return len(links)


def _link(
    document: Document, citation: Citation, page: int | None, *, created: bool = False
) -> Evidence:
    evidence = Evidence(document=document, citation=citation, page=page, created_citation=created)
    evidence.full_clean()
    evidence.save()
    _add_concerned_persons(document, citation)
    return evidence


def _add_concerned_persons(document: Document, citation: Citation) -> None:
    """Ajoute au document les personnes du sujet qui n'y figurent pas encore.

    Les partenaires d'une union sont « conjoints » ; les autres sont « mentionnés », rôle
    à préciser ensuite : un acte de mariage prouve aussi la naissance des parents, qui
    n'en sont pas le sujet. Les participants d'un événement ne sont pas ajoutés d'office.
    """
    subject = citation.event or citation
    if subject.union is not None:
        role = DocumentPerson.Role.SPOUSE
        persons = [subject.union.partner1, subject.union.partner2]
    else:
        role = DocumentPerson.Role.MENTIONED
        persons = [subject.person]
    linked = set(document.person_links.values_list("person_id", flat=True))
    DocumentPerson.objects.bulk_create(
        DocumentPerson(document=document, person=person, role=role)
        for person in persons
        if person is not None and person.pk not in linked
    )


def person_documents(person: Person) -> list[PersonDocument]:
    """Les documents où figure une personne, avec ses rôles, dans l'ordre des documents."""
    links = (
        DocumentPerson.objects.filter(person=person)
        .select_related("document")
        .order_by("document__date_sort", "document__title", "document_id", "pk")
    )
    documents: dict[int, tuple[Document, list[str]]] = {}
    for link in links:
        documents.setdefault(link.document_id, (link.document, []))[1].append(link.role)
    # Les documents non datés en dernier, comme partout.
    found = sorted(documents.values(), key=lambda item: item[0].date_sort is None)
    return [PersonDocument(document, tuple(roles)) for document, roles in found]


def person_document_counts() -> dict[int, int]:
    """Le nombre de documents où figure chaque personne (celles qui en ont). Une requête."""
    counts = DocumentPerson.objects.values("person").annotate(
        total=Count("document", distinct=True)
    )
    return {row["person"]: row["total"] for row in counts.order_by()}


def document_persons(document: Document) -> list[DocumentPerson]:
    """Les personnes d'un document et leurs rôles."""
    return list(document.person_links.select_related("person"))


def document_evidences(document: Document) -> list[Evidence]:
    """Ce que prouve un document, par page, avec le sujet de chaque citation chargé."""
    return list(document.evidences.select_related("citation__source", "citation__event", *_SUBJECT))


@dataclass(frozen=True)
class CitationDocument:
    document: Document
    page: int | None  # page du PDF


def citation_documents(citations: list[Citation]) -> dict[int, CitationDocument]:
    """Le document et la page de chaque citation qui en a un, par identifiant de citation.

    Une requête, aucune sans citation.
    """
    if not citations:
        return {}
    evidences = Evidence.objects.filter(citation__in=citations).select_related("document")
    return {e.citation_id: CitationDocument(e.document, e.page) for e in evidences}


def document_illustrations(document: Document) -> tuple[list[Event], list[Union]]:
    """Les événements et les unions qu'un document illustre (sans les prouver), leurs
    personnes chargées. Deux requêtes."""
    events = document.events.select_related("person", *_UNION).order_by("date_sort", "pk")
    unions = document.unions.select_related("partner1", "partner2").order_by("pk")
    return list(events), list(unions)
