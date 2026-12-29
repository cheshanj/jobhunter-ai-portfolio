from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.errors import http_exception_handler
from api.main import mount_frontend
from starlette.exceptions import HTTPException as StarletteHTTPException


def test_mount_frontend_serves_spa_index(tmp_path: Path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<div id=\"root\">JobHunter UI</div>", encoding="utf-8")

    app = FastAPI()
    mount_frontend(app, dist)

    client = TestClient(app)
    assert client.get("/").text == "<div id=\"root\">JobHunter UI</div>"
    assert client.get("/jobs").text == "<div id=\"root\">JobHunter UI</div>"


def test_mount_frontend_does_not_swallow_api_404s(tmp_path: Path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<div id=\"root\">JobHunter UI</div>", encoding="utf-8")

    app = FastAPI()
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    mount_frontend(app, dist)

    response = TestClient(app).get("/api/missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert response.json()["error"]["message"] == "Not Found"
