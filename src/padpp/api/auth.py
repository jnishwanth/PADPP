"""Who is asking. A role comes from the key in the X-API-Key header: viewer, privileged or admin.

Each role may do what the ones below it may.
"""

import hmac
from collections.abc import Callable

from fastapi import Request

from padpp.settings import Settings

ROLES = ("viewer", "privileged", "admin")  # weakest first


class ApiError(Exception):
    """An error reply: a status and a short code such as `not_found`, and nothing else."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def role_of(settings: Settings, key: str | None) -> str | None:
    """The role this key opens, or None. Every key is compared, so the time taken does not
    say which one was close."""
    keys = {
        "viewer": settings.viewer_key,
        "privileged": settings.privileged_key,
        "admin": settings.admin_key,
    }
    found = None
    for role, wanted in keys.items():
        if key is not None and hmac.compare_digest(key.encode(), wanted.encode()):
            found = role
    return found


def requires(settings: Settings, role: str) -> Callable[[Request], str]:
    """A check for a route: the caller's role, or an error if it is not `role` or above."""
    needed = ROLES.index(role)

    def check(request: Request) -> str:
        key = request.headers.get("x-api-key")
        if not key:
            raise ApiError(401, "missing_key")
        found = role_of(settings, key)
        if found is None:
            raise ApiError(401, "invalid_key")
        request.state.role = found  # for the request log
        if ROLES.index(found) < needed:
            raise ApiError(403, "forbidden")
        return found

    return check
