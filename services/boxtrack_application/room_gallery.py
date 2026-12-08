"""Built-in representative artwork, not an actual inventory photograph."""

IMAGE_IDS = frozenset((
    "living-room", "primary-bedroom", "bathroom", "kitchen",
    "storage-room", "basement", "kids-room-1", "kids-room-2",
    "kids-room-3", "bedroom-1", "bedroom-2", "bedroom-3",
    "ensuite", "garage", "office", "laundry-room",
))


def normalize_gallery_image(payload):
    if not isinstance(payload, dict) or set(payload) != {"imageId"}:
        raise ValueError("Expected imageId")
    image_id = payload["imageId"]
    if image_id is not None and (not isinstance(image_id, str) or image_id not in IMAGE_IDS):
        raise ValueError("Unknown room gallery image")
    return image_id
