"""Réglages Django du projet Généalogie.

Les valeurs qui changent d'une machine à l'autre (clé secrète, mode debug,
base de données…) sont lues depuis l'environnement ou depuis un fichier `.env`
à la racine du projet ; voir `.env.example`.
"""

import mimetypes
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1", "[::1]"]),
    MEDIA_ROOT=(str, ""),
    DOCUMENT_MAX_SIZE_MB=(int, 50),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")


# Applications

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Documentation de l'API (django-ninja) servie localement, sans CDN.
    "ninja",
    # Applications du projet
    "apps.core",
    "apps.genealogy",
    "apps.gedcom",
    "apps.api",
    "apps.layouts",
    "apps.documents",
    # Après apps.genealogy : son admin étend celle des lieux.
    "apps.geocoding",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Base de données : SQLite par défaut, toute autre base via DATABASE_URL.

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Mots de passe

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Langue et fuseau horaire

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True


# Fichiers statiques

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Sous Windows, Python lit les types MIME dans le registre, où un autre logiciel a pu
# déclarer « .js » en text/plain : le navigateur refuserait alors les modules JavaScript.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


# Documents (scans, PDF). Aucune URL publique : une vue de l'application sert les fichiers.
# Un chemin relatif part de la racine du projet.

MEDIA_ROOT = BASE_DIR / (env("MEDIA_ROOT") or "media")
DOCUMENT_MAX_SIZE_MB = env("DOCUMENT_MAX_SIZE_MB")


# Courriels : affichés dans la console (outil local, aucun envoi réel).

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}
