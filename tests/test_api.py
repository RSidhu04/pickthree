import os

import pytest
from fastapi.testclient import TestClient

from app.db import Base, make_engine, normalize_url
from app.main import create_app


@pytest.fixture
def db_url(tmp_path):
    """SQLite by default. Set TEST_DATABASE_URL to run against real Postgres (CI does)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        engine = make_engine(url)
        Base.metadata.drop_all(engine)
        engine.dispose()
        return url
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def client(db_url, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(create_app(db_url)) as c:
        yield c


def test_health_reports_database(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["database"] in {"sqlite", "postgresql"}
    assert body["ai_summaries"] is False


def test_listings_are_seeded_and_ranked(client):
    body = client.get("/api/listings", params={"strategy": "flip"}).json()
    assert len(body["listings"]) == 25
    assert body["pending_hidden"] == 5
    assert body["listings"][0]["rank"] == 1
    assert body["listings"][0]["evaluations"]["flip"]["worksheet"]


def test_include_pending_shows_all_thirty(client):
    body = client.get("/api/listings", params={"include_pending": True}).json()
    assert len(body["listings"]) == 30


def test_rejects_unknown_strategy(client):
    assert client.get("/api/listings", params={"strategy": "wholesale"}).status_code == 422


def test_shortlist_add_note_and_remove(client):
    assert client.put("/api/shortlist/P021", json={"note": "Call agent Tuesday"}).status_code == 200
    saved = client.get("/api/shortlist").json()["listings"]
    assert [l["id"] for l in saved] == ["P021"]
    assert saved[0]["note"] == "Call agent Tuesday"

    listing = next(l for l in client.get("/api/listings").json()["listings"] if l["id"] == "P021")
    assert listing["shortlisted"] is True

    client.delete("/api/shortlist/P021")
    assert client.get("/api/shortlist").json()["listings"] == []


def test_shortlist_unknown_listing_is_404(client):
    assert client.put("/api/shortlist/NOPE", json={"note": ""}).status_code == 404


def test_shortlist_and_assumptions_survive_a_restart(db_url, monkeypatch):
    """A redeploy is a fresh process on the same database. Nothing should be lost or duplicated."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(create_app(db_url)) as first:
        first.put("/api/shortlist/P004", json={"note": "Drive by Friday"})
        a = first.get("/api/assumptions").json()["assumptions"]
        a["interest_rate"] = 0.065
        assert first.put("/api/assumptions", json=a).status_code == 200

    with TestClient(create_app(db_url)) as second:
        saved = second.get("/api/shortlist").json()["listings"]
        assert [(l["id"], l["note"]) for l in saved] == [("P004", "Drive by Friday")]
        assert second.get("/api/assumptions").json()["assumptions"]["interest_rate"] == 0.065
        assert len(second.get("/api/listings", params={"include_pending": True}).json()["listings"]) == 30


def test_changing_assumptions_changes_the_math(client):
    before = client.get("/api/listings/P004", params={"strategy": "rental"}).json()
    a = client.get("/api/assumptions").json()["assumptions"]
    a["interest_rate"] = 0.09
    client.put("/api/assumptions", json=a)
    after = client.get("/api/listings/P004", params={"strategy": "rental"}).json()
    assert (after["evaluations"]["rental"]["metrics"]["monthly_cash_flow"]
            < before["evaluations"]["rental"]["metrics"]["monthly_cash_flow"])

    client.post("/api/assumptions/reset")
    reset = client.get("/api/listings/P004", params={"strategy": "rental"}).json()
    assert reset["evaluations"]["rental"]["metrics"] == before["evaluations"]["rental"]["metrics"]


def test_invalid_assumptions_are_rejected(client):
    a = client.get("/api/assumptions").json()["assumptions"]
    a["vacancy_pct"] = 2
    assert client.put("/api/assumptions", json=a).status_code == 422


def test_pending_listing_detail_is_still_reachable(client):
    # P009 is Pending: hidden from the default list, but a direct link still works.
    body = client.get("/api/listings/P009").json()
    assert body["status"] == "Pending"
    assert any(i["code"] == "pending" for i in body["issues"])


def test_ai_summary_is_off_without_a_key(client):
    r = client.post("/api/listings/P021/summary", params={"strategy": "flip"})
    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "PickThree" in r.text


def test_homepage_answers_head_requests(client):
    # Found in the Render deploy logs: HEAD / returned 405 Method Not Allowed.
    r = client.head("/")
    assert r.status_code == 200
    assert r.content == b""


@pytest.mark.parametrize("raw, expected", [
    ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
    ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("sqlite:///./x.db", "sqlite:///./x.db"),
])
def test_database_url_normalization(raw, expected):
    assert normalize_url(raw) == expected
