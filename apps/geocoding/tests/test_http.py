"""Client HTTP réel, avec ``urlopen`` simulé : correspondance des erreurs."""

import io
import json
from urllib.error import HTTPError, URLError

import pytest

from apps.geocoding import http


class Response(io.BytesIO):
    pass


def serve(monkeypatch, outcome):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        if isinstance(outcome, Exception):
            raise outcome
        return Response(outcome)

    monkeypatch.setattr(http, "urlopen", fake_urlopen)
    return requests


def http_error(code):
    return HTTPError("https://exemple.test/", code, "erreur", {}, None)


def test_json_and_headers(monkeypatch):
    requests = serve(monkeypatch, json.dumps({"a": 1}).encode())
    assert http.UrllibClient().get_json("https://exemple.test/") == {"a": 1}
    request, timeout = requests[0]
    assert request.get_header("User-agent") == "genealogie-geocodage/1.0"
    assert timeout == http.TIMEOUT


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (http_error(404), http.NotFound),
        (http_error(429), http.ServiceRefused),
        (http_error(403), http.ServiceRefused),
        (http_error(503), http.ServiceError),
        (URLError("nom inconnu"), http.ServiceError),
        (TimeoutError("délai"), http.ServiceError),
        (b"<html>pas du JSON</html>", http.ServiceError),
    ],
)
def test_errors(monkeypatch, outcome, expected):
    serve(monkeypatch, outcome)
    with pytest.raises(expected):
        http.UrllibClient().get_json("https://exemple.test/")


def test_refused_is_a_service_error():
    assert issubclass(http.ServiceRefused, http.ServiceError)
