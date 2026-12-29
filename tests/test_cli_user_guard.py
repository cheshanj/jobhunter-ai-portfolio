"""Tests for the CLI single-user guard in main.get_current_user_id."""
import sqlite3

import pytest

import main
import config


def _users_conn(n: int, *, start_id: int = 1) -> sqlite3.Connection:
    """Return an in-memory connection with ``n`` active users."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE users("
        "id INTEGER PRIMARY KEY, is_active INTEGER, role TEXT, email TEXT,"
        "display_name TEXT, avatar_url TEXT, created_at TEXT, updated_at TEXT,"
        "last_login_at TEXT)"
    )
    for i in range(start_id, start_id + n):
        conn.execute("INSERT INTO users(id, is_active, role) VALUES (?, 1, 'user')", (i,))
    conn.commit()
    return conn


@pytest.fixture()
def clean_cli_setting(monkeypatch):
    """Reset cli_user_id to the shim default with no explicit override."""
    monkeypatch.setattr(config.settings, "cli_user_id", 1, raising=False)
    config.settings.model_fields_set.discard("cli_user_id")
    yield


def test_single_user_returns_shim(clean_cli_setting):
    assert main.get_current_user_id(conn=_users_conn(1)) == 1


def test_single_user_returns_actual_active_identity(clean_cli_setting):
    assert main.get_current_user_id(conn=_users_conn(1, start_id=7)) == 7


def test_no_users_table_rows_returns_shim(clean_cli_setting):
    # Zero users (fresh/pre-auth DB) is treated as single-user-safe.
    assert main.get_current_user_id(conn=_users_conn(0)) == 1


def test_multi_user_without_override_refuses(clean_cli_setting):
    with pytest.raises(main.CliUserResolutionError, match="active accounts"):
        main.get_current_user_id(conn=_users_conn(3))


def test_multi_user_with_valid_override(monkeypatch):
    monkeypatch.setattr(config.settings, "cli_user_id", 2, raising=False)
    config.settings.model_fields_set.add("cli_user_id")
    try:
        assert main.get_current_user_id(conn=_users_conn(3)) == 2
    finally:
        config.settings.model_fields_set.discard("cli_user_id")


def test_multi_user_with_missing_override_account(monkeypatch):
    monkeypatch.setattr(config.settings, "cli_user_id", 99, raising=False)
    config.settings.model_fields_set.add("cli_user_id")
    try:
        with pytest.raises(main.CliUserResolutionError, match="does not match"):
            main.get_current_user_id(conn=_users_conn(3))
    finally:
        config.settings.model_fields_set.discard("cli_user_id")


def test_single_user_with_invalid_explicit_override_refuses(monkeypatch):
    monkeypatch.setattr(config.settings, "cli_user_id", 99, raising=False)
    config.settings.model_fields_set.add("cli_user_id")
    try:
        with pytest.raises(main.CliUserResolutionError, match="does not match"):
            main.get_current_user_id(conn=_users_conn(1, start_id=7))
    finally:
        config.settings.model_fields_set.discard("cli_user_id")
