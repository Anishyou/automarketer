"""The permission matrix: the single place that decides which role may do what (FR-A3)."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Literal

from app.domain.accounts import Role


class Permission(StrEnum):
    view = "view"  # read workspace data
    edit = "edit"  # create and change content (brands, posts, assets, approvals)
    manage = "manage"  # workspace settings, members, API keys, audit log
    own = "own"  # owner-only: admin views, workspace deletion


MATRIX: Mapping[Permission, frozenset[Role]] = {
    Permission.view: frozenset({Role.owner, Role.admin, Role.editor, Role.viewer}),
    Permission.edit: frozenset({Role.owner, Role.admin, Role.editor}),
    Permission.manage: frozenset({Role.owner, Role.admin}),
    Permission.own: frozenset({Role.owner}),
}

# The roles a person can hand out, for example to an API key (FR-A4): never owner.
Assignable = Literal[Role.admin, Role.editor, Role.viewer]


def allows(role: Role, permission: Permission) -> bool:
    return role in MATRIX[permission]
