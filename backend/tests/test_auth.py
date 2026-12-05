"""Operator API keys (API_KEYS_FILE).

The demo identities have public keys, including an admin. These tests pin
what changes when an operator supplies their own keys: only hashed keys from
the file are accepted, the demo keys stop working, a bad file stops startup
with a message that never contains a key or hash, and the file can be
edited without a restart.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.config import get_settings
from app.guardrails import auth
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture()
def keys_env(offline_env: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = Path(offline_env) / "api_keys.json"
    monkeypatch.setenv("API_KEYS_FILE", str(path))
    get_settings.cache_clear()
    auth.reset_cache()
    yield path
    auth.reset_cache()


def write_keys(path: Path, *entries: dict[str, Any]) -> None:
    path.write_text(json.dumps({"keys": list(entries)}), encoding="utf-8")


def bump_mtime(path: Path) -> None:
    """Filesystems with coarse timestamps can give two quick writes the same
    mtime; move it forward explicitly so the reload is what is tested."""
    st = path.stat()
    os.utime(path, (st.st_atime, st.st_mtime + 5))


def client() -> TestClient:
    from app.main import create_app

    return TestClient(create_app())


# ------------------------------------------------------------- demo mode


def test_without_a_keys_file_the_demo_identities_work(offline_env: Any) -> None:
    auth.reset_cache()
    assert auth.resolve_user("demo-local")["user_id"] == "demo"
    with pytest.raises(HTTPException) as exc:
        auth.resolve_user("nope")
    assert exc.value.status_code == 401


# ------------------------------------------------------- operator keys


def test_a_generated_key_authenticates_its_user(keys_env: Path) -> None:
    key, entry = auth.new_key_entry("alice", "acme", roles=["finance"], clearance="CONFIDENTIAL")
    write_keys(keys_env, entry)

    user = auth.resolve_user(key)
    assert user["user_id"] == "alice"
    assert user["tenant_id"] == "acme"
    assert user["roles"] == ["finance"]
    assert user["clearance"] == "CONFIDENTIAL"
    assert user["is_admin"] is False
    assert "key_sha256" not in user and "note" not in user


def test_the_file_stores_only_a_hash(keys_env: Path) -> None:
    key, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    assert key not in keys_env.read_text(encoding="utf-8")
    assert entry["key_sha256"] == auth.hash_key(key)


def test_demo_keys_stop_working_once_a_file_is_set(keys_env: Path) -> None:
    """THE reason for this feature: admin-local is published in the repo."""
    _, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    for demo_key in ("demo-local", "admin-local"):
        with pytest.raises(HTTPException) as exc:
            auth.resolve_user(demo_key)
        assert exc.value.status_code == 401


def test_the_hash_itself_is_not_a_key(keys_env: Path) -> None:
    _, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    with pytest.raises(HTTPException):
        auth.resolve_user(entry["key_sha256"])


def test_two_keys_for_one_user_allow_rotation(keys_env: Path) -> None:
    old, e1 = auth.new_key_entry("alice", "acme", note="old")
    new, e2 = auth.new_key_entry("alice", "acme", note="new")
    write_keys(keys_env, e1, e2)
    assert auth.resolve_user(old)["user_id"] == auth.resolve_user(new)["user_id"] == "alice"


def test_editing_the_file_takes_effect_without_a_restart(keys_env: Path) -> None:
    key, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    auth.resolve_user(key)

    other, other_entry = auth.new_key_entry("bob", "acme")
    write_keys(keys_env, other_entry)  # alice's key revoked
    bump_mtime(keys_env)
    with pytest.raises(HTTPException):
        auth.resolve_user(key)
    assert auth.resolve_user(other)["user_id"] == "bob"


def test_a_broken_edit_keeps_the_last_good_keys(keys_env: Path) -> None:
    """A typo in a live file must not lock every user out at once."""
    key, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    auth.resolve_user(key)

    keys_env.write_text("{ not json", encoding="utf-8")
    bump_mtime(keys_env)
    assert auth.resolve_user(key)["user_id"] == "alice"


def test_a_missing_file_fails_closed(keys_env: Path) -> None:
    with pytest.raises(HTTPException) as exc:
        auth.resolve_user("anything")
    assert exc.value.status_code == 503


def test_the_returned_user_is_a_copy(keys_env: Path) -> None:
    key, entry = auth.new_key_entry("alice", "acme", roles=["finance"])
    write_keys(keys_env, entry)
    auth.resolve_user(key)["is_admin"] = True
    assert auth.resolve_user(key)["is_admin"] is False


# ------------------------------------------------------------ validation


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda e: e.update(is_admn=True), "is_admn"),  # a typo must not pass silently
        (lambda e: e.update(key_sha256="not-a-hash"), "key_sha256"),
        (lambda e: e.update(clearance="TOP"), "clearance"),
        (lambda e: e.update(daily_query_limit=-1), "daily_query_limit"),
        (lambda e: e.pop("tenant_id"), "tenant_id"),
    ],
)
def test_an_invalid_entry_is_rejected_by_field(mutate: Any, expected: str) -> None:
    _, entry = auth.new_key_entry("alice", "acme")
    mutate(entry)
    with pytest.raises(auth.ApiKeysFileError) as exc:
        auth.parse_keys_file(json.dumps({"keys": [entry]}))
    message = str(exc.value)
    assert expected in message
    assert "alice" in message  # names the entry
    if len(str(entry.get("key_sha256", ""))) == 64:
        assert entry["key_sha256"] not in message  # never the hash


@pytest.mark.parametrize("text", ["{ not json", "[]", '{"keys": []}', '{"users": [{}]}'])
def test_a_malformed_file_is_rejected(text: str) -> None:
    with pytest.raises(auth.ApiKeysFileError):
        auth.parse_keys_file(text)


def test_a_repeated_hash_is_rejected() -> None:
    _, entry = auth.new_key_entry("alice", "acme")
    with pytest.raises(auth.ApiKeysFileError, match="repeats"):
        auth.parse_keys_file(json.dumps({"keys": [entry, {**entry, "user_id": "bob"}]}))


# ---------------------------------------------------------------- startup


def test_an_invalid_file_stops_startup(keys_env: Path) -> None:
    keys_env.write_text('{"keys": [{"user_id": "alice"}]}', encoding="utf-8")
    with pytest.raises(auth.ApiKeysFileError):
        client()


def test_end_to_end_over_http(keys_env: Path) -> None:
    key, entry = auth.new_key_entry("alice", "acme")
    write_keys(keys_env, entry)
    with client() as c:
        assert c.get("/v1/documents", headers={"x-api-key": key}).status_code == 200
        assert c.get("/v1/documents", headers={"x-api-key": "admin-local"}).status_code == 401


# ------------------------------------------------------------------- tool


def test_new_key_prints_a_loadable_entry_and_keeps_the_key_off_stdout(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert auth.main(["new-key", "--user-id", "alice", "--tenant-id", "acme", "--admin"]) == 0
    out, err = capsys.readouterr()
    entry = json.loads(out)
    assert entry["is_admin"] is True
    key = err.split(": ", 1)[1].splitlines()[0]
    assert auth.hash_key(key) == entry["key_sha256"]
    assert key not in out
    assert auth.parse_keys_file(json.dumps({"keys": [entry]}))


def test_check_reports_a_bad_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "keys.json"
    bad.write_text('{"keys": []}', encoding="utf-8")
    assert auth.main(["check", str(bad)]) == 1
    _, entry = auth.new_key_entry("alice", "acme")
    write_keys(bad, entry)
    assert auth.main(["check", str(bad)]) == 0
    assert "1 key(s) for 1 user(s)" in capsys.readouterr().out
