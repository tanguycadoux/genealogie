from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("personnes/<int:person_id>/", views.person, name="person"),
]
