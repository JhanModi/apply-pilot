from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from applypilot.api.main import create_app
from applypilot.config import Settings


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyze_saves_nothing_until_the_user_approves(client: TestClient, posting: str) -> None:
    analyzed = client.post("/analyze", json={"source": posting})
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert body["status"] == "pending_review"
    assert client.get("/applications").json() == []

    approved = {
        "posting_source": body["posting_source"],
        "skills": [r["skill"] for r in body["requirements"]],
        "gaps": ["Kubernetes"],
        "draft": body["draft"],
    }
    saved = client.post("/applications", json=approved)
    assert saved.status_code == 201
    assert [a["id"] for a in client.get("/applications").json()] == [saved.json()["id"]]


def test_analyze_refuses_files_outside_the_data_folder(client: TestClient) -> None:
    assert client.post("/analyze", json={"source": "pyproject.toml"}).status_code == 403
