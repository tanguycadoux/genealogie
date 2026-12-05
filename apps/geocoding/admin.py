"""Géocodage depuis l'administration des lieux.

Le domaine (``apps.genealogy``) ne connaît pas le géocodage : c'est cette application
qui étend la saisie des lieux. Elle remplace l'enregistrement de ``Place`` par une
sous-classe de :class:`~apps.genealogy.admin.PlaceAdmin`, qui ajoute :

- l'action « Géocoder les lieux sélectionnés » sur la liste ;
- un bouton « Géocoder » sur la fiche d'un lieu.

Retirer ``apps.geocoding`` de ``INSTALLED_APPS`` rend la saisie des lieux d'origine,
sans rien changer au domaine. Cela suppose que ``apps.genealogy`` la précède dans
``INSTALLED_APPS`` (Django découvre les modules ``admin`` dans cet ordre).

Les appels se font pendant la requête HTTP, à une requête par seconde : une action
traite au plus :data:`MAX_PLACES_PER_ACTION` lieux ; au-delà, la commande
``geocode_places`` est faite pour ça.
"""

from django.contrib import admin, messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse

from apps.genealogy.admin import PlaceAdmin
from apps.genealogy.models import Place
from apps.geocoding import geocoder
from apps.geocoding.http import ServiceRefused
from apps.geocoding.models import GeocodingCache

MAX_PLACES_PER_ACTION = 20

admin.site.unregister(Place)


@admin.register(Place)
class GeocodingPlaceAdmin(PlaceAdmin):
    actions = [*(PlaceAdmin.actions or ()), "geocode_selected"]
    change_form_template = "geocoding/place_change_form.html"

    @admin.action(description="Géocoder les lieux sélectionnés", permissions=["change"])
    def geocode_selected(self, request, queryset):
        # Demande explicite : un lieu déjà géocodé l'est à nouveau. Les coordonnées
        # saisies ou importées sont écartées d'emblée, sans appel réseau.
        places = list(queryset.with_hierarchy().order_by("pk"))
        protected = [place for place in places if not place.can_be_geocoded]
        candidates = [place for place in places if place.can_be_geocoded]
        postponed = candidates[MAX_PLACES_PER_ACTION:]
        summary = self.run(request, candidates[:MAX_PLACES_PER_ACTION])
        summary.counts[geocoder.Status.SKIPPED] += len(protected)
        self.message_user(request, f"Géocodage : {summary}.", messages.SUCCESS)
        if protected:
            self.message_user(
                request,
                f"{len(protected)} lieu(x) ignoré(s) : leurs coordonnées ont été saisies "
                "à la main ou importées, elles ne sont jamais remplacées.",
                messages.INFO,
            )
        if postponed:
            self.message_user(
                request,
                f"{len(postponed)} lieu(x) non traité(s) : une action en géocode au plus "
                f"{MAX_PLACES_PER_ACTION} (une requête par seconde). Pour un grand nombre "
                "de lieux, utiliser la commande « python manage.py geocode_places ».",
                messages.WARNING,
            )

    def run(self, request, places):
        """Géocode les lieux, signale les erreurs et renvoie le décompte."""
        coder, summary = geocoder.default_geocoder(), geocoder.Summary()
        for place in places:
            try:
                outcome = coder.geocode(place, refresh=True)
            except ServiceRefused as error:
                self.message_user(
                    request,
                    f"Géocodage interrompu : {error}. Réessayer plus tard.",
                    messages.ERROR,
                )
                break
            summary.add(outcome)
            if outcome.status == geocoder.Status.ERROR:
                self.message_user(
                    request, f"Erreur pour « {place} » : {outcome.reason}.", messages.ERROR
                )
        return summary

    def get_urls(self):
        info = self.opts.app_label, self.opts.model_name
        return [
            path(
                "<path:object_id>/geocode/",
                self.admin_site.admin_view(self.geocode_view),
                name="{}_{}_geocode".format(*info),
            ),
            *super().get_urls(),
        ]

    def geocode_view(self, request, object_id):
        """Bouton « Géocoder » de la fiche : POST seulement, puis retour à la fiche."""
        place = get_object_or_404(self.get_queryset(request), pk=object_id)
        change_url = reverse(
            f"admin:{self.opts.app_label}_{self.opts.model_name}_change", args=[place.pk]
        )
        if request.method != "POST" or not self.has_change_permission(request, place):
            return redirect(change_url)
        if not place.can_be_geocoded:
            self.message_user(
                request,
                "Ce lieu a des coordonnées saisies à la main ou importées : elles ne sont "
                "jamais remplacées. Les effacer d'abord pour le géocoder.",
                messages.WARNING,
            )
            return redirect(change_url)
        summary = self.run(request, [place])
        if summary.counts[geocoder.Status.FOUND]:
            place.refresh_from_db()
            self.message_user(
                request,
                f"Lieu géocodé : {place.latitude}, {place.longitude}.",
                messages.SUCCESS,
            )
        elif summary.counts[geocoder.Status.NOT_FOUND]:
            self.message_user(request, "Aucune coordonnée trouvée pour ce lieu.", messages.WARNING)
        return redirect(change_url)


@admin.register(GeocodingCache)
class GeocodingCacheAdmin(admin.ModelAdmin):
    """Consultation du cache ; supprimer une réponse la fait redemander au prochain
    géocodage (utile après avoir corrigé un nom de lieu introuvable)."""

    list_display = ["query", "provider", "found", "latitude", "longitude", "fetched_at"]
    list_filter = ["provider", "found"]
    search_fields = ["query"]
    readonly_fields = list_display

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
