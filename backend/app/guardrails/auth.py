"""API-key auth: resolve the x-api-key header to a user, else 401.

Role in architecture: this layer resolves *identity* — user, tenant, roles,
clearance, limits — for authorization, quotas and trace ownership. Identities
come from one of two places:

  API_KEYS_FILE unset  five built-in demo identities (below), so tenant
                       isolation, role sharing and clearance can be tried from
                       a browser with nothing but a different key. Their keys
                       are public: never expose this mode to a network.
  API_KEYS_FILE set    only the keys in that file. It stores the sha256 of
                       each key, never the key itself, so a leaked file leaks
                       nothing usable. The demo keys stop working.

Create a key with:

    python -m app.guardrails.auth new-key --user-id alice --tenant-id acme

The user record is the input to guardrails/access.context_for(). Fields:

  user_id             stable identity; owns documents, traces and cases
  tenant_id           the organisation; documents never cross it
  roles               strings matched against a document's allowed_roles
  clearance           ClassificationLevel the caller may read up to
  is_admin            tenant admin: sees every document in the tenant,
                      bypasses quotas, may promote regressions
  daily_query_limit   0 = unlimited
  upload_doc_limit    live documents the user may hold
  upload_bytes_limit  total bytes of those documents
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import get_settings
from app.models.schemas import ClassificationLevel
from app.observability.logging import get_logger

log = get_logger(__name__)

# Two tenants and four roles, so tenant isolation, role sharing and clearance
# can all be exercised from a browser with nothing but a different API key.
_LOCAL_USERS: dict[str, dict[str, Any]] = {
    "demo-local": {
        "user_id": "demo",
        "tenant_id": "acme",
        "roles": ["employee"],
        "clearance": "INTERNAL",
        "is_admin": False,
        "daily_query_limit": 50,
    },
    "admin-local": {
        "user_id": "admin",
        "tenant_id": "acme",
        "roles": ["employee", "admin"],
        "clearance": "RESTRICTED",
        "is_admin": True,
        "daily_query_limit": 0,
    },
    "finance-local": {
        "user_id": "finance",
        "tenant_id": "acme",
        "roles": ["employee", "finance"],
        "clearance": "CONFIDENTIAL",
        "is_admin": False,
        "daily_query_limit": 50,
    },
    "contractor-local": {
        "user_id": "contractor",
        "tenant_id": "acme",
        "roles": ["contractor"],
        "clearance": "PUBLIC",
        "is_admin": False,
        "daily_query_limit": 50,
    },
    "globex-local": {
        "user_id": "globex-user",
        "tenant_id": "globex",
        "roles": ["employee"],
        "clearance": "INTERNAL",
        "is_admin": False,
        "daily_query_limit": 50,
    },
}


class ApiKeyEntry(BaseModel):
    """One entry of API_KEYS_FILE. Unknown fields are rejected, so a typo such
    as "is_admn" fails startup instead of silently granting less (or more)."""

    model_config = ConfigDict(extra="forbid")

    key_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    user_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    roles: list[str] = Field(default_factory=list)
    clearance: ClassificationLevel = ClassificationLevel.INTERNAL
    is_admin: bool = False
    daily_query_limit: int = Field(default=50, ge=0)
    upload_doc_limit: int = Field(default=50, ge=0)
    upload_bytes_limit: int = Field(default=200_000_000, ge=0)
    # Free text for the operator ("laptop key, rotated 2026-12"); never used.
    note: str = ""

    def user(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"key_sha256", "note"})


class ApiKeysFileError(RuntimeError):
    """API_KEYS_FILE is missing or invalid. Raised at startup, not per request."""


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def parse_keys_file(text: str, source: str = "API_KEYS_FILE") -> dict[str, dict[str, Any]]:
    """Parse the file into {sha256: user record}.

    Error messages name the entry by position and user_id, never by hash, so
    they are safe to log.
    """
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ApiKeysFileError(f"{source} is not valid JSON: {exc}") from exc
    entries = raw.get("keys") if isinstance(raw, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ApiKeysFileError(f'{source} must be {{"keys": [ ... ]}} with at least one entry')

    users: dict[str, dict[str, Any]] = {}
    for i, item in enumerate(entries):
        label = f"{source} entry {i}"
        if isinstance(item, dict) and item.get("user_id"):
            label += f" (user_id={item['user_id']!r})"
        try:
            entry = ApiKeyEntry.model_validate(item)
        except ValidationError as exc:
            fields = ", ".join(".".join(map(str, e["loc"])) or "entry" for e in exc.errors())
            raise ApiKeysFileError(f"{label} is invalid: {fields}") from None
        if entry.key_sha256 in users:
            raise ApiKeysFileError(f"{label} repeats a key hash used by an earlier entry")
        users[entry.key_sha256] = entry.user()
    return users


# The parsed file, keyed by (path, mtime): editing the file rotates keys
# without a restart, and an unchanged file costs one stat() per request.
_cache_lock = threading.Lock()
_cache: tuple[str, float, dict[str, dict[str, Any]]] | None = None


def configured_keys() -> dict[str, dict[str, Any]] | None:
    """The operator's keys, or None when API_KEYS_FILE is unset (demo mode).

    Raises ApiKeysFileError when the file is set but unreadable or invalid.
    A broken edit to a running server's file keeps serving the last good
    version, so a typo cannot lock every user out at once.
    """
    global _cache
    configured = get_settings().api_keys_file.strip()
    if not configured:
        return None
    path = Path(configured)
    try:
        mtime = Path(path).stat().st_mtime
    except OSError as exc:
        raise ApiKeysFileError(f"API_KEYS_FILE {path} cannot be read: {exc.strerror}") from None
    with _cache_lock:
        if _cache is not None and _cache[0] == str(path):
            if _cache[1] == mtime:
                return _cache[2]
            try:
                users = parse_keys_file(Path(path).read_text(encoding="utf-8"))
            except (ApiKeysFileError, OSError) as exc:
                log.error("API_KEYS_FILE edit rejected, still serving the previous keys: %s", exc)
                return _cache[2]
        else:
            try:
                users = parse_keys_file(Path(path).read_text(encoding="utf-8"))
            except OSError as exc:
                raise ApiKeysFileError(
                    f"API_KEYS_FILE {path} cannot be read: {exc.strerror}"
                ) from None
        _cache = (str(path), mtime, users)
        return users


def reset_cache() -> None:
    """Test helper."""
    global _cache
    with _cache_lock:
        _cache = None


def resolve_user(x_api_key: str = Header(...)) -> dict[str, Any]:
    """FastAPI dependency: x-api-key -> user record, else 401.

    Returns a copy so no request can mutate the shared record.
    """
    try:
        keys = configured_keys()
    except ApiKeysFileError as exc:
        # Fail closed: no key is accepted while the file cannot be read.
        log.error("%s", exc)
        raise HTTPException(status_code=503, detail="authentication is not available") from None
    user = _LOCAL_USERS.get(x_api_key) if keys is None else keys.get(hash_key(x_api_key))
    if user is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    return dict(user)


def require_admin(user: dict[str, Any]) -> dict[str, Any]:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="admin only")
    return user


# ---------------------------------------------------------------- key tool


def new_key_entry(
    user_id: str,
    tenant_id: str,
    *,
    roles: list[str] | None = None,
    clearance: str = "INTERNAL",
    is_admin: bool = False,
    note: str = "",
) -> tuple[str, dict[str, Any]]:
    """A fresh random key and the API_KEYS_FILE entry for it.

    The key is shown once and never stored; only its hash goes in the file.
    The entry is validated here, so what the tool prints always loads.
    """
    key = "cb_" + secrets.token_urlsafe(32)
    entry = ApiKeyEntry(
        key_sha256=hash_key(key),
        user_id=user_id,
        tenant_id=tenant_id,
        roles=roles or [],
        clearance=ClassificationLevel(clearance),
        is_admin=is_admin,
        note=note,
    )
    return key, entry.model_dump(mode="json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.guardrails.auth", description="Manage Citebound API keys."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new-key", help="generate a key and its API_KEYS_FILE entry")
    new.add_argument("--user-id", required=True)
    new.add_argument("--tenant-id", required=True)
    new.add_argument("--role", action="append", default=[], dest="roles")
    new.add_argument(
        "--clearance", default="INTERNAL", choices=[c.value for c in ClassificationLevel]
    )
    new.add_argument("--admin", action="store_true")
    new.add_argument("--note", default="")
    check = sub.add_parser("check", help="validate an API_KEYS_FILE")
    check.add_argument("path", type=Path)
    args = parser.parse_args(argv)

    if args.command == "new-key":
        key, entry = new_key_entry(
            args.user_id,
            args.tenant_id,
            roles=args.roles,
            clearance=args.clearance,
            is_admin=args.admin,
            note=args.note,
        )
        print(f"API key (shown once, give it to {args.user_id}): {key}", file=sys.stderr)
        print('Add this entry to the "keys" list in API_KEYS_FILE:', file=sys.stderr)
        print(json.dumps(entry, indent=2))
        return 0

    try:
        users = parse_keys_file(args.path.read_text(encoding="utf-8"), source=str(args.path))
    except (ApiKeysFileError, OSError) as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 1
    print(f"ok: {len(users)} key(s) for {len({u['user_id'] for u in users.values()})} user(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
