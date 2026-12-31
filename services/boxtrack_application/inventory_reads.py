"""Ordinary inventory read use cases shared by HA and hosted deployments.

The deployment must authenticate the principal before calling this service and
supply a trusted, live access check. There is no default or fallback check.
This is an application interface, not a GroundCore client or permission engine.
"""
from collections.abc import Callable
from contextlib import contextmanager
from uuid import UUID, RFC_4122

from sqlalchemy.engine import Engine

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.inventory import InventoryReader, Page, SearchMatch
from .records import location_record, container_record, catalogue_record, placement_record, search_record, placement_asset_record, asset_purchase_record
from .activity import activity_record
from .label_codes import parse_label_code
from .shared_media import encoded_image
from .store_names import DEFAULT_STORES, rank_store_names
from .type_details import (GROUP_READS, MAX_GROUP_SEGMENTS, definition_state, group_details, group_segments, match_page,
                           match_records, member_page, type_page, type_record)


class InventoryNotFound(LookupError):
    """Missing or not visible; do not distinguish the two at the HTTP boundary."""


class InventoryAccessUnavailable(RuntimeError):
    """The trusted adapter cannot establish current access; no fallback."""


# Arguments: authenticated account ID, requested household ID.
ReadAccessCheck = Callable[[UUID, UUID], bool]


def _mapped_page(page: Page, mapper) -> Page[dict]:
    # Map while the transaction is alive. Return plain values, not ORM objects.
    return Page(tuple(mapper(row) for row in page.items),
                page.total_count, page.page, page.page_size)


def _require_uuidv7(value: UUID, field: str):
    if not isinstance(value, UUID) or value.version != 7 or value.variant != RFC_4122:
        raise ValueError(f"{field} must be a UUIDv7")


class InventoryReadService:
    """Run each read in its own freshly authorized household transaction."""

    _quantity_contract = 1
    _catalogue_record = staticmethod(catalogue_record)
    _placement_record = staticmethod(placement_record)
    _search_record = staticmethod(search_record)
    _placement_asset_record = staticmethod(placement_asset_record)
    _activity_record = staticmethod(activity_record)

    @staticmethod
    def _segment_quantity(row):
        if type(row.quantity) is not int or row.quantity_unit != "count":
            raise ValueError("Measured placement requires a newer inventory contract")
        return row.quantity

    @staticmethod
    def _total_quantity(quantity, _unit):
        return quantity

    @staticmethod
    def _stock_details_record(placement, lot):
        from .stock_details import stock_details_record
        return stock_details_record(placement, lot)

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck, type_details: bool = False):
        """`type_details` adds the reviewed local Type and stock fields (#178)
        and lets every barcode of a Type find it.

        Off by default, so the hosted contract, which shares these methods,
        returns the fields and finds the rows it always did.
        """
        if not callable(check_access):
            raise TypeError("A trusted inventory access check is required")
        if type(type_details) is not bool:
            raise TypeError("Explicit Type detail opt-in required")
        self._engine = engine
        self._check_access = check_access
        self._type_details = type_details

    def _read_transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=self._quantity_contract)

    @contextmanager
    def _reader(self, *, account_id: UUID, group_id: UUID):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        # Check before obtaining a session, on every operation, including when
        # the group has no rows. Only explicit True permits access. The adapter
        # must raise InventoryAccessUnavailable on a known dependency failure;
        # unexpected exceptions also propagate, never grant access.
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with self._read_transaction(group_id) as session:
            yield InventoryReader(session, all_barcodes=self._type_details)

    def warranty_policies(self, *, account_id: UUID, group_id: UUID,
                          page: int = 1, page_size: int = 50, query: str | None = None) -> Page[dict]:
        from .warranty_policy import warranty_policy_record
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.warranty_policies(page=page, page_size=page_size, query=query),
                                warranty_policy_record)

    def warranty_policy(self, policy_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        from .warranty_policy import warranty_policy_record
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(policy_id, "policy ID")
            row = reader.warranty_policy(policy_id)
            if row is None:
                raise InventoryNotFound("Inventory not found")
            return warranty_policy_record(row)

    def locations(self, *, account_id: UUID, group_id: UUID,
                  page: int = 1, page_size: int = 50, query: str | None = None) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.locations(page=page, page_size=page_size, query=query), location_record)

    def containers(self, *, account_id: UUID, group_id: UUID,
                   page: int = 1, page_size: int = 50, query: str | None = None) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.containers(page=page, page_size=page_size, query=query), container_record)

    def store_names(self, *, account_id: UUID, group_id: UUID, query: str = "",
                    limit: int = DEFAULT_STORES) -> list[dict]:
        """Store names this household has used, most used first (#272)."""
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return rank_store_names(reader.store_spellings(), query=query, limit=limit)

    def location_gallery(self, location_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(location_id, "location ID")
            row = reader.location(location_id)
            if row is None:
                raise InventoryNotFound("Inventory not found")
            return {"imageId": row.gallery_image_id, "version": row.version}

    def custom_location_image(self, location_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(location_id, "location ID")
            result = reader.legacy_media(location_id, item=False)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            row, assets = result
            return {"version": row.version, "image": encoded_image(assets[0][0]) if assets else None}

    def location_containers(self, location_id: UUID, *, account_id: UUID,
                            group_id: UUID, page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(location_id, "location ID")
            result = reader.location_containers(location_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            def project(box):
                event = reader.container_confirmation(box.id)
                confirmation = None
                if (event is not None and event.details["locationId"] == str(box.location_id)
                        and event.details["version"] <= box.version):
                    record = activity_record(event)
                    confirmation = {
                        "locationId": record["details"]["locationId"],
                        "version": record["details"]["version"],
                        "recordedAt": record["occurredAt"],
                    }
                return {"container": container_record(box), "confirmation": confirmation}
            return _mapped_page(result, project)

    def catalogue_by_barcode(self, code: str, *, account_id: UUID, group_id: UUID,
                             page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return type_page(self, reader, reader.catalogue_by_barcode(code, page=page, page_size=page_size))

    def stock_by_barcode(self, code: str, *, account_id: UUID, group_id: UUID,
                         page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return match_page(self, reader, reader.stock_by_barcode(code, page=page, page_size=page_size))

    def barcode_matches(self, codes: tuple[str, ...], *, account_id: UUID, group_id: UUID) -> dict:
        """Types with any of these exact barcodes and their stock, for the barcode
        lookup (#237): the first page of each, with how many there are in all."""
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            types = type_page(self, reader, reader.catalogue_by_barcode(*codes))
            stock = match_page(self, reader, reader.stock_by_barcode(*codes))
            return {"types": list(types.items), "typeCount": types.total_count,
                    "stock": list(stock.items), "stockCount": stock.total_count}

    def container_stock(self, container_id: UUID, *, account_id: UUID, group_id: UUID,
                        page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            result = reader.container_stock(container_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return match_page(self, reader, result)

    def catalogue_items(self, *, account_id: UUID, group_id: UUID,
                        page: int = 1, page_size: int = 50, query: str | None = None) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return type_page(self, reader, reader.catalogue_items(page=page, page_size=page_size, query=query))

    def item_photos(self, item_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            result = reader.legacy_media(item_id, item=True)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            parent, assets = result
            return {"version": parent.version, "photos": [
                {"slot": position, "image": encoded_image(asset)} for asset, position in assets]}

    def asset_purchase(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            result = reader.asset_purchase(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return asset_purchase_record(*result)

    def stock_view(self, *, account_id: UUID, group_id: UUID, purpose=None, expires_by=None,
                   unknown_expiry=False, query=None, barcode=None, container_id=None,
                   item_id=None, page=1, page_size=50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            for value, name in ((container_id, "container ID"), (item_id, "item ID")):
                if value is not None:
                    _require_uuidv7(value, name)
            result = reader.stock_view(purpose=purpose, expires_by=expires_by, unknown_expiry=unknown_expiry,
                query=query, barcode=barcode, container_id=container_id, item_id=item_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            matches = match_records(self, reader, [SearchMatch(item, placement, container)
                                                   for item, placement, container, _ in result.items])
            return Page(tuple({"match": match, "details": self._stock_details_record(placement, lot)}
                              for match, (_, placement, _, lot) in zip(matches, result.items)),
                        result.total_count, result.page, result.page_size)

    def stock_details(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            result = reader.stock_details(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return self._stock_details_record(*result)

    def purchase_warranty(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        """Read frozen terms without changing the ordinary purchase contract."""
        from .warranty_policy import purchase_warranty_record
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            result = reader.purchase_warranty(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return purchase_warranty_record(*result)

    def placement_asset(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            result = reader.placement_asset(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return self._placement_asset_record(*result)

    def item_information(self, item_id: UUID, *, account_id: UUID, group_id: UUID, exact_count_total=False) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            result = reader.item_information(item_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            item, quantity, count = result
            if not exact_count_total and quantity > 9_007_199_254_740_991:
                raise InventoryAccessUnavailable("Recorded quantity exceeds safe client integer range")
            return {"item": type_record(self, reader, item), "recordedQuantity": quantity,
                    "placementCount": count, "description": item.description, "notes": item.notes}

    def placement_information(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            result = reader.placement_information(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return match_records(self, reader, (result,), list_members=True)[0]

    @contextmanager
    def _detail_reader(self, *, account_id, group_id):
        """Reads that exist only with the Type detail opt-in."""
        if not self._type_details:
            raise RuntimeError("Type details are not part of this contract")
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            yield reader

    def display_group_members(self, placement_id: UUID, *, account_id: UUID, group_id: UUID,
                              page: int = 1, page_size: int = 50) -> Page[dict]:
        """The whole display group of one segment, whatever its size."""
        with self._detail_reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(placement_id, "placement ID")
            reader._validate_page(page, page_size)
            match = reader.placement_information(placement_id)
            if match is None:
                raise InventoryNotFound("Inventory not found")
            return member_page(self, reader, match.placement, page, page_size)

    def display_group_details(self, placement_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        """What the display group of one segment has in common, and the token
        that changes it as a whole (detail_writes.set_group_details)."""
        from .stock_quantities import StockConflict
        from .type_detail_rules import DetailConflict
        for _ in range(GROUP_READS):
            # Each try is a whole read, in a transaction and with an access check of its own.
            with self._detail_reader(account_id=account_id, group_id=group_id) as reader:
                _require_uuidv7(placement_id, "placement ID")
                match = reader.placement_information(placement_id)
                if match is None:
                    raise InventoryNotFound("Inventory not found")
                rows = group_segments(reader, match.placement)
                if len(rows) > MAX_GROUP_SEGMENTS:
                    raise DetailConflict("group_limit")
                result = group_details(self, reader, match.placement, rows)
            if result is not None:
                return result
        raise StockConflict("The group changed during every read")

    def item_details(self, item_id: UUID, *, account_id: UUID, group_id: UUID,
                     page: int = 1, page_size: int = 50) -> Page[dict]:
        """The details of a Type, archived ones last."""
        with self._detail_reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            result = reader.all_type_definitions(item_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return _mapped_page(result, definition_state)

    def item_barcodes(self, item_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        """The barcodes of a Type and the version that a change of them needs."""
        with self._detail_reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            # The version first: with a change in between, the caller gets an
            # old version for new barcodes, and its write is refused. The other
            # way round it would overwrite barcodes it never saw.
            version = reader.type_version(item_id)
            if version is None:
                raise InventoryNotFound("Inventory not found")
            return {"itemId": str(item_id), "version": version,
                    "barcodes": list(reader.type_barcodes([item_id]).get(item_id, ()))}

    def item_placements(self, item_id: UUID, *, account_id: UUID, group_id: UUID,
                        page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            result = reader.item_placements(item_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return match_page(self, reader, result)

    def container(self, container_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            record = reader.container(container_id)
            if record is None:
                raise InventoryNotFound("Inventory not found")
            return container_record(record)

    def resolve_label(self, code: str, *, account_id: UUID, group_id: UUID) -> dict:
        """Resolve a typed pointer only within the freshly authorized household."""
        label_group, kind, resource_id = parse_label_code(code)
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            if label_group != group_id:
                raise InventoryNotFound("Inventory not found")
            if kind == "container":
                box = reader.container(resource_id)
                if box is not None:
                    return {"kind": kind, "container": container_record(box)}
            else:
                location = reader.location(resource_id)
                if location is not None:
                    return {"kind": kind, "location": location_record(location)}
            raise InventoryNotFound("Inventory not found")

    def container_placements(self, container_id: UUID, *, account_id: UUID,
                             group_id: UUID, page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            result = reader.container_placements(container_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return _mapped_page(result, self._placement_record)

    def search(self, query: str, *, account_id: UUID, group_id: UUID,
               page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return match_page(self, reader, reader.search(query, page=page, page_size=page_size))


    def activity(self, *, account_id: UUID, group_id: UUID,
                 page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.activity(page=page, page_size=page_size), self._activity_record)

    def item_activity(self, item_id: UUID, *, account_id: UUID,
                      group_id: UUID, page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(item_id, "item ID")
            result = reader.item_activity(item_id, page=page, page_size=page_size, details=self._type_details)
            if result is None:
                raise InventoryNotFound("Inventory not found")

            def summary(row):
                # Return only the reviewed labels and time, and for a change of
                # Item details the number of units. Never expose activity
                # details, actors or private packing receipts.
                kind = row.kind
                if row.subject_type == "placement" and kind == "metadata_changed":
                    record = self._activity_record(row)
                    return {"kind": {"set_details": "details_changed",
                                     "undo_details": "details_change_undone"}[row.details["operation"]],
                            "occurredAt": record["occurredAt"], "quantity": record["details"]["quantity"]}
                if row.subject_type == "placement":
                    if kind == "move":
                        kind = "stock_moved"
                    else:
                        kind = {
                            "acquire": "stock_added",
                            "undo_acquire": "stock_addition_undone",
                            "undo_transfer": "stock_move_undone",
                            "consume": "stock_consumed",
                            "production_input": "stock_production_input",
                            "production_output": "stock_production_output",
                        }[row.details["operation"]]
                return {"kind": kind, "occurredAt": self._activity_record(row)["occurredAt"]}

            return _mapped_page(result, summary)

    def container_activity(self, container_id: UUID, *, account_id: UUID,
                           group_id: UUID, page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            result = reader.container_activity(container_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return _mapped_page(result, lambda row: {
                "kind": row.kind, "occurredAt": self._activity_record(row)["occurredAt"],
            })

    def container_confirmation(self, container_id: UUID, *, account_id: UUID,
                               group_id: UUID) -> dict | None:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            box = reader.container(container_id)
            if box is None:
                raise InventoryNotFound("Inventory not found")
            event = reader.container_confirmation(container_id)
            if event is None or event.details["locationId"] != str(box.location_id):
                return None
            return self._activity_record(event)
