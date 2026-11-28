"""Week 6: roles and data segregation.

Roles
  admin          - everything
  manager        - all stores, upload, approve digests/summaries, export
  analyst        - all stores, read + export, cannot approve
  store_manager  - ONLY their own stores, read + export

Data segregation is enforced in one place: allowed_stores(user). Every data
read in the API, UI and question interface passes this list to the database
query, so a store manager can never see another store's rows.

NOTE: this demo picks the user from config/users.example.json without a
password. For a real client this must sit behind proper login (e.g. Microsoft
Entra ID single sign-on). See docs/security.md.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

PERMISSIONS = {
    "admin": {"view_all", "upload", "approve", "export", "refresh", "manage"},
    "manager": {"view_all", "upload", "approve", "export", "refresh"},
    "analyst": {"view_all", "export"},
    "store_manager": {"export"},
}


@dataclass
class User:
    username: str
    role: str
    stores: list[str] = field(default_factory=list)  # used only for store_manager
    display_name: str = ""

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS.get(self.role, set())


class AccessDenied(PermissionError):
    pass


def require(user: User, permission: str) -> None:
    if not user.can(permission):
        raise AccessDenied(f"User '{user.username}' ({user.role}) is not allowed to {permission}")


def allowed_stores(user: User) -> list[str] | None:
    """None = no restriction (all stores). A list = only these stores."""
    if user.can("view_all"):
        return None
    return list(user.stores)


def check_store_access(user: User, store_id: str) -> None:
    allowed = allowed_stores(user)
    if allowed is not None and store_id not in allowed:
        raise AccessDenied(f"User '{user.username}' cannot see store {store_id}")


def load_users(path: str | Path) -> dict[str, User]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    users = {}
    for u in data:
        if u["role"] not in PERMISSIONS:
            raise ValueError(f"Unknown role {u['role']} for {u['username']}")
        users[u["username"]] = User(u["username"], u["role"], u.get("stores", []), u.get("display_name", ""))
    return users
