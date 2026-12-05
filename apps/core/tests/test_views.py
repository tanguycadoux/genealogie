import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_home_page_responds(client):
    response = client.get(reverse("core:home"))

    assert response.status_code == 200
    assert "Généalogie" in response.content.decode()
