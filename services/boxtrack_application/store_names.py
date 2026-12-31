"""Store names a household has used, to suggest in the Store field (#272). Reads only.

They come from the recorded purchases of assets and from "Store" on stock. There
is no list of stores of its own. A store name is household data: never put one
into activity, receipts, logs or an error.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable

DEFAULT_STORES, MAX_STORES = 20, 50
MAX_QUERY = 200


def rank_store_names(recorded: Iterable[tuple[str, int]], *, query: str = "", limit: int = DEFAULT_STORES) -> list[dict]:
    """`recorded` has each exact text and how often it is recorded; one may occur twice.

    Trimmed and compared here, not in SQL: which letters are equal, and what
    LOWER does to them, depends on the engine and on its collation.
    """
    if not isinstance(query, str) or len(query) > MAX_QUERY:
        raise ValueError(f"Search query must contain at most {MAX_QUERY} characters")
    if type(limit) is not int or not 1 <= limit <= MAX_STORES:
        raise ValueError(f"limit must be 1 to {MAX_STORES}")
    stores = defaultdict(Counter)
    for text, uses in recorded:
        spelling = text.strip()
        if spelling:
            stores[spelling.casefold()][spelling] += uses
    wanted = query.strip().casefold()
    # Always the same order: equal counts go by name, equally used spellings too.
    found = sorted((-spellings.total(), name) for name, spellings in stores.items() if wanted in name)
    return [{"name": min(stores[name].items(), key=lambda item: (-item[1], item[0]))[0], "useCount": -uses}
            for uses, name in found[:limit]]
