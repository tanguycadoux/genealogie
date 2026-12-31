from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("personnes/", views.person_list, name="people"),
    path("personnes/<int:person_id>/", views.person, name="person"),
    path("documents/<int:document_id>/", views.document_page, name="document"),
    path("documents/<int:document_id>/fichier/", views.document_file, name="document_file"),
    path(
        "documents/<int:document_id>/vignette/",
        views.document_thumbnail,
        name="document_thumbnail",
    ),
    path("reseau/", views.network, name="network"),
    path("reseau/<int:person_id>/", views.network, name="network_person"),
    path("arbre/", views.tree, name="tree"),
    path("arbre/<int:person_id>/", views.tree, name="tree_person"),
    path("frise/", views.timeline, name="timeline"),
    path("frise/<int:person_id>/", views.timeline, name="timeline_person"),
    path("carte/", views.event_map, name="map"),
    path("carte/<int:person_id>/", views.event_map, name="map_person"),
    path("carte/migrations/", views.migrations, name="migrations"),
    path("carte/migrations/<int:person_id>/", views.migrations, name="migrations_person"),
]
