"""Household authorization boundary for future GroundCore integration.

No production authentication is implemented here. The development stub is
explicitly opt-in and rejects every environment except local/test.
"""
from dataclasses import dataclass
import os


class AuthorizationUnavailable(RuntimeError):
    """No trustworthy household identity provider was configured."""


@dataclass(frozen=True)
class HouseholdContext:
    household_id: str
    actor_id: str
    permissions: frozenset[str]

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise PermissionError(f"Missing required permission: {permission}")


def get_development_context(env=None) -> HouseholdContext:
    """Return a test identity ONLY in explicitly configured local/test runs.

    This function does not inspect browser-supplied household headers and must
    never be used to authorize a deployed application.
    """
    settings = os.environ if env is None else env
    mode = settings.get("BOXTRACK_ENV", "").lower()
    if mode not in {"local", "test"}:
        raise AuthorizationUnavailable("GroundCore unavailable outside local/test")
    if settings.get("BOXTRACK_USE_DEV_AUTH") != "1":
        raise AuthorizationUnavailable("Development identity stub is disabled")
    household = settings.get("BOXTRACK_DEV_HOUSEHOLD", "").strip()
    actor = settings.get("BOXTRACK_DEV_ACTOR", "").strip()
    if not household or not actor:
        raise AuthorizationUnavailable("Dev household and actor are required")
    allowed = {"inventory.view", "inventory.add", "inventory.update"}
    requested = settings.get("BOXTRACK_DEV_PERMISSIONS", "inventory.view")
    permissions = frozenset(x.strip() for x in requested.split(",") if x.strip())
    if not permissions or not permissions.issubset(allowed):
        raise AuthorizationUnavailable("Invalid development permissions")
    return HouseholdContext(household, actor, permissions)


def get_authenticated_context():
    """Integration hook: must use verified GroundCore assertions in production."""
    raise AuthorizationUnavailable("GroundCore household integration not yet implemented")
