"""API-key auth: resolve the x-api-key header to a user, else 401.

Role in architecture: this layer resolves *identity* — user, tenant, roles,
clearance, limits — for authorization, quotas and trace ownership. Identities
are a fixed fixture of demo users (below), which is what lets tenant
isolation, role sharing and clearance be exercised from a browser with
nothing but a different API key. There is no SSO yet; see the README's known
limitations.

The user record is the input to guardrails/access.context_for(). Fields:

  user_id            stable identity; owns documents, traces and cases
  tenant_id          the organisation; documents never cross it
  roles              strings matched against a document's allowed_roles
  clearance          ClassificationLevel the caller may read up to
  is_admin           tenant admin: sees every document in the tenant,
                     bypasses quotas, may promote regressions
  daily_query_limit  0 = unlimited
"""

from __future__ import annotations

from typing import Any

from fastapi import Header, HTTPException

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


def resolve_user(x_api_key: str = Header(...)) -> dict[str, Any]:
    """FastAPI dependency: x-api-key -> user record, else 401.

    Returns a copy so no request can mutate the shared fixture.
    """
    user = _LOCAL_USERS.get(x_api_key)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    return dict(user)


def require_admin(user: dict[str, Any]) -> dict[str, Any]:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="admin only")
    return user
