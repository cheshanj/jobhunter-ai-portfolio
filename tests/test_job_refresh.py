"""Job-feed refresh orchestration tests."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app
from db import database as db
from services import settings as settings_service


client = TestClient(app)


def _profile(name: str, active: bool = True) -> dict:
    return {
        "name": name,
        "keywords": "office administrator",
        "location": "Vancouver, BC",
        "radius_km": 50,
        "boards": ["jobbank"],
        "results_per_board": 10,
        "remote": False,
        "job_type": None,
        "is_active": active,
    }


def _task(status: str = "queued") -> dict:
    return {
        "id": "refresh-task",
        "kind": "scrape",
        "label": "Refresh job feed",
        "status": status,
        "created_at": "2026-07-19T00:00:00+00:00",
        "started_at": None,
        "finished_at": None,
        "message": "Queued",
        "result": None,
        "error": None,
        "attempts": 0,
        "worker_id": None,
        "progress_current": None,
        "progress_total": None,
    }


def test_refresh_active_profiles_runs_only_active_profiles(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "refresh.db")
    db.init_db()
    settings_service.create_search_profile(1, _profile("Active search"))
    settings_service.create_search_profile(1, _profile("Paused search", active=False))

    calls: list[tuple[str, int | None]] = []

    def fake_run(profile, verbose, user_id=None):
        calls.append((profile["name"], user_id))
        return {
            "jobs_found": 5,
            "jobs_new": 2,
            "jobs_duplicate": 3,
            "jobs_cross_board": 0,
            "jobs_failed": 0,
        }

    with patch("scraper.runner.run_profile", side_effect=fake_run):
        result = settings_service.refresh_active_search_profiles(1)

    assert calls == [("Active search", 1)]
    assert result["profiles_run"] == 1
    assert result["jobs_new"] == 2
    active = settings_service.get_search_profile_by_name(1, "Active search")
    paused = settings_service.get_search_profile_by_name(1, "Paused search")
    assert active["last_run_at"] is not None
    assert paused["last_run_at"] is None


def test_refresh_endpoint_queues_active_profiles():
    with (
        patch("api.routers.settings.svc.list_search_profiles", return_value=[_profile("Active")]),
        patch("api.routers.settings.list_tasks", return_value=[]),
        patch("api.routers.settings.submit_task", return_value=_task()) as submit,
    ):
        response = client.post("/api/v1/settings/profiles/scrape-active")

    assert response.status_code == 200
    assert response.json()["id"] == "refresh-task"
    assert submit.call_args.kwargs["owner_user_id"] == 1


def test_refresh_endpoint_requires_an_active_profile():
    with patch("api.routers.settings.svc.list_search_profiles", return_value=[]):
        response = client.post("/api/v1/settings/profiles/scrape-active")

    assert response.status_code == 409
    assert "active search profile" in response.json()["error"]["message"].lower()


def test_refresh_endpoint_reuses_running_scrape():
    running = _task("running")
    with (
        patch("api.routers.settings.svc.list_search_profiles", return_value=[_profile("Active")]),
        patch("api.routers.settings.list_tasks", return_value=[running]),
        patch("api.routers.settings.submit_task") as submit,
    ):
        response = client.post("/api/v1/settings/profiles/scrape-active")

    assert response.status_code == 200
    assert response.json()["status"] == "running"
    submit.assert_not_called()
