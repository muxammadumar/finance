"""Tests for serving the built Mini App under /app/."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import webapp_static


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "_nuxt").mkdir()
    (tmp_path / "_nuxt" / "entry.js").write_text("console.info('app')")
    (tmp_path / "index.html").write_text("<html>index</html>")
    (tmp_path / "200.html").write_text("<html>spa</html>")
    (tmp_path.parent / "secret.txt").write_text("do not serve")
    monkeypatch.setattr(webapp_static, "WEBAPP_DIR", tmp_path)
    app = FastAPI()
    app.include_router(webapp_static.router)
    return TestClient(app)


def test_root_serves_index(client):
    resp = client.get("/app/")

    assert resp.status_code == 200
    assert "index" in resp.text


def test_bare_path_redirects_to_slash(client):
    resp = client.get("/app", follow_redirects=False)

    assert resp.status_code in (301, 307, 308)
    assert resp.headers["location"].endswith("/app/")


def test_asset_is_served(client):
    resp = client.get("/app/_nuxt/entry.js")

    assert resp.status_code == 200
    assert "app" in resp.text


def test_unknown_route_falls_back_to_spa(client):
    resp = client.get("/app/debts/Javohir")

    assert resp.status_code == 200
    assert "spa" in resp.text


@pytest.mark.parametrize("path", ["/app/../secret.txt", "/app/%2e%2e/secret.txt", "/app/_nuxt/../../secret.txt"])
def test_paths_outside_the_folder_are_not_served(client, path):
    resp = client.get(path)

    assert "do not serve" not in resp.text


def test_missing_build_is_503(monkeypatch, tmp_path):
    monkeypatch.setattr(webapp_static, "WEBAPP_DIR", tmp_path / "missing")
    app = FastAPI()
    app.include_router(webapp_static.router)

    assert TestClient(app).get("/app/").status_code == 503
