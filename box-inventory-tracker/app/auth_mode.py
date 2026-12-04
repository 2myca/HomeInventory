"""Fail-closed authentication mode boundary for the legacy Home Assistant UI.

A true local-mode flag is permitted ONLY in a Home Assistant deployment.
The legacy Flask app cannot be imported by cloud or GroundCore-mode servers.
This guard does not implement GroundCore login; the modern application must
use the GroundCore 0.7.0 gateway instead of the legacy app.
"""
import os


def require_ha_local_mode(environ=None):
    """Refuse to construct the unauthenticated legacy app outside explicit HA-local mode."""
    values = os.environ if environ is None else environ
    if (values.get("BOXTRACK_DEPLOYMENT") != "home-assistant"
            or values.get("BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED") != "true"):
        raise RuntimeError(
            "Legacy Home Assistant UI disabled. GroundCore mode must use "
            "the authenticated GroundCore gateway and separate BoxTrack API."
        )
