from django.shortcuts import render


def home(request):
    """Page d'accueil (provisoire, remplacée par la recherche de personnes en #15)."""
    return render(request, "core/home.html")
