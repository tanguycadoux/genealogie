from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("personnes/<int:person_id>/", views.person, name="person"),
    path("reseau/", views.network, name="network"),
    path("reseau/<int:person_id>/", views.network, name="network_person"),
]
