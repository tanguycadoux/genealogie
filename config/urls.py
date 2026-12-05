"""Routes principales du projet."""

from django.contrib import admin
from django.urls import include, path

from apps.api.api import api

# Titres de l'administration, qui sert à la saisie des données (voir apps/genealogy/admin.py).
admin.site.site_header = "Généalogie — administration"
admin.site.site_title = "Généalogie"
admin.site.index_title = "Saisie des données"

urlpatterns = [
    path("admin/", admin.site.urls),
    # API JSON des affichages ; documentation interactive : /api/v1/docs.
    path("api/v1/", api.urls),
    path("", include("apps.core.urls")),
]
