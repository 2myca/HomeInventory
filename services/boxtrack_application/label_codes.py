"""Versioned BoxTrack QR pointer; never a credential, URL or mutable name."""
import re
from uuid import UUID

# Canonical lowercase RFC 9562 UUIDv7; fixed ASCII length and exact grammar.
UUID7_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
CODE_PATTERN = re.compile(rf"boxtrack:v1:({UUID7_PATTERN}):(container|location):({UUID7_PATTERN})", re.ASCII)


def parse_label_code(value: str) -> tuple[UUID, str, UUID]:
    if not isinstance(value, str) or len(value) > 100:
        raise ValueError("Invalid BoxTrack label")
    match = CODE_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError("Invalid BoxTrack label")
    group, kind, resource = match.groups()
    return UUID(group), kind, UUID(resource)
