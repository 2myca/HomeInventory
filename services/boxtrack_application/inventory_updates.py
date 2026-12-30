"""Version-checked metadata updates; not mounted as HTTP endpoints."""
from collections.abc import Mapping
from uuid import UUID
from uuid6 import uuid7

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, MediaLink, MediaAsset, Placement, IndividualAsset, AssetPurchase, WarrantyPolicy, PurchaseWarrantySnapshot, StockLot
from services.boxtrack_persistence.creation_receipts import create_once
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .lock_order import lock_rows, share_types
from .records import (catalogue_record, catalogue_text_record, location_record, container_record, container_snapshot,
                      CONTAINER_DETAIL_FIELDS, placement_asset_record, asset_purchase_record)
from .write_validation import (PermissionCheck, authorize_write, normalize_text,
                               normalize_idempotency_key, parse_body_uuid, normalize_container_details)

from .activity import append_activity, activity_record, optional_id
from .quantity_projections import canonical_catalogue
from .asset_purchase import normalize_asset_purchase
from .stock_details import normalize_stock_details, stock_details_record
from .segment_identity import carried_columns, copy_detail_values
from .stock_quantities import (catalogue_basis, require_basis, requested_quantity, debit_stock,
                               receipt_amount, stored_quantity, storage_amount)
from .warranty_policy import (POLICY_FIELDS, normalize_warranty_policy, warranty_policy_record,
                              purchase_warranty_record)
from .room_gallery import normalize_gallery_image
from .custom_images import normalize_custom_image
from .shared_media import GLOBAL, TARGETS, target_filter, create_asset, add_link, legacy_state

UPDATE_PERMISSION = "boxtrack.inventory.update"
MAX_VERSION = 2_147_483_647


class InventoryPreconditionRequired(ValueError):
    """The caller must supply a resource version."""


class InventoryVersionMismatch(ValueError):
    """The resource changed since the caller read it."""


class ContainerRelocationConflict(ValueError):
    """A container is already at the requested physical location."""


def require_expected_version(expected_version):
    if expected_version is None:
        raise InventoryPreconditionRequired("A current version is required")
    if type(expected_version) is not int or not 1 <= expected_version <= MAX_VERSION:
        raise ValueError("Version must be a positive integer")


class InventoryUpdateService:
    """Shared update use cases with mandatory live access and permission checks."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _metadata_transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _authorize(self, account_id, group_id, record_id, expected_version):
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        UPDATE_PERMISSION)
        _require_uuidv7(record_id, "resource ID")
        require_expected_version(expected_version)

    def update_warranty_policy(self, policy_id: UUID, payload: Mapping, *, account_id: UUID,
                               group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, policy_id, expected_version)
        normalized = normalize_warranty_policy(payload)
        fields = {attr: normalized[wire] for wire, attr in POLICY_FIELDS.items()}
        return self._update(WarrantyPolicy, policy_id, group_id, expected_version, fields,
                            warranty_policy_record, account_id, "warrantyPolicy")

    def update_location(self, location_id: UUID, payload: Mapping, *, account_id: UUID,
                        group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, location_id, expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"name"}:
            raise ValueError("Location update requires only name")
        fields = {"name": normalize_text(payload["name"], "name", 200)}
        return self._update(Location, location_id, group_id, expected_version, fields, location_record, account_id, "location")

    def set_location_gallery(self, location_id: UUID, payload: Mapping, *, account_id: UUID,
                             group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, location_id, expected_version)
        image_id = normalize_gallery_image(payload)
        return self._legacy_photo("location", location_id, 1, None, image_id,
                                  account_id, group_id, expected_version, gallery=True)

    def set_custom_location_image(self, location_id: UUID, payload: Mapping, *, account_id: UUID,
                                  group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, location_id, expected_version)
        return self._legacy_photo("location", location_id, 1, normalize_custom_image(payload), None,
                                  account_id, group_id, expected_version)

    def set_item_photo(self, item_id: UUID, slot: int, payload: Mapping, *, account_id: UUID,
                       group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, item_id, expected_version)
        if type(slot) is not int or not 1 <= slot <= 4:
            raise ValueError("Invalid legacy photo slot")
        return self._legacy_photo("item", item_id, slot, normalize_custom_image(payload), None,
                                  account_id, group_id, expected_version)

    def _legacy_photo(self, kind, resource, position, image, gallery_id, account_id,
                      group_id, expected_version, *, gallery=False):
        # Transitional draft.13/15 routes now use the same shared library.
        # Replacing or clearing a link never deletes the underlying asset.
        model, _, subject = TARGETS[kind]
        try:
            with self._metadata_transaction(group_id) as session:
                parent = session.scalar(select(model).where(model.group_id == group_id,
                    model.id == resource).with_for_update())
                if parent is None:
                    raise InventoryNotFound("Inventory not found")
                if parent.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if parent.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                existing = session.scalar(select(MediaLink).where(
                    *target_filter(group_id, kind, resource), MediaLink.audience_id == GLOBAL,
                    MediaLink.position == position))
                if existing is not None:
                    session.delete(existing)
                    session.flush()
                if image is not None:
                    asset = create_asset(session, group_id, kind, parent.name, image)
                    add_link(session, group_id, kind, resource, asset.id, position)
                if kind == "location":
                    if gallery_id is not None:
                        system_asset = session.scalar(select(MediaAsset).where(
                            MediaAsset.group_id == GLOBAL, MediaAsset.visibility == 'system',
                            MediaAsset.system_key == gallery_id))
                        if system_asset is None:
                            raise InventoryNotFound('Inventory not found')
                        add_link(session, group_id, kind, resource, system_asset.id, position, asset_group=GLOBAL)
                    # Link helpers flush; defer parent changes until after them
                    # so SQLAlchemy's version counter advances exactly once.
                    parent.gallery_image_id = gallery_id
                parent.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type=subject, subject_id=resource,
                                details={"version": parent.version, "fields": ["photos"]})
                if gallery:
                    return {"version": parent.version, "imageId": parent.gallery_image_id}
                return legacy_state(session, parent, kind)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def update_catalogue_item(self, item_id: UUID, payload: Mapping, *, account_id: UUID,
                              group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, item_id, expected_version)
        if not isinstance(payload, Mapping) or not payload or set(payload) - {"name", "upc", "category"}:
            raise ValueError("Invalid catalogue update body")
        fields = {}
        for name, limit in (("name", 200), ("upc", 64), ("category", 200)):
            if name in payload:
                fields[name] = normalize_text(payload[name], name, limit, optional=name != "name")
        mapper = canonical_catalogue if self._canonical_quantities else catalogue_record
        return self._update(CatalogueItem, item_id, group_id, expected_version, fields, mapper, account_id, "catalogueItem")

    def update_stock_details(self, placement_id: UUID, payload: Mapping, *, account_id: UUID,
                             group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, placement_id, expected_version)
        action, fields = normalize_stock_details(payload, quantity_parser=lambda value:
            requested_quantity(value, canonical=self._canonical_quantities))
        if action == "editLot":
            if type(payload["lotVersion"]) is not int:
                raise ValueError("Current lot version required")
            require_expected_version(payload["lotVersion"])
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
                source = self._asset_placement(session, group_id, placement_id)
                if source is None:
                    raise InventoryNotFound("Inventory not found")
                if source.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if source.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                unit = catalogue_basis(session, group_id, source.item_id)
                if not self._canonical_quantities:
                    require_basis(unit, "count")
                if stored_quantity(source.quantity, unit).amount <= 0:
                    raise ValueError("Positive recorded stock required")
                lot = None
                if source.lot_id is not None:
                    lot = session.scalar(select(StockLot).where(
                        StockLot.group_id == group_id, StockLot.item_id == source.item_id,
                        StockLot.id == source.lot_id,
                    ).with_for_update())
                    if lot is None:
                        raise InventoryNotFound("Inventory not found")
                result = source
                changed = ["purpose"] if action == "allocate" else ["lot"]
                if action == "createLot":
                    if lot is not None or source.asset_id is not None:
                        raise ValueError("Stock already has an individual or lot identity")
                    lot = StockLot(group_id=group_id, id=uuid7(), item_id=source.item_id, **fields)
                    session.add(lot)
                    session.flush()
                    source.lot_id = lot.id
                elif action == "editLot":
                    if lot is None:
                        raise ValueError("No recorded lot")
                    if lot.version != payload["lotVersion"]:
                        raise InventoryVersionMismatch("Lot version changed")
                    if lot.version == MAX_VERSION:
                        raise OverflowError("Lot version exhausted")
                    for field, value in fields.items():
                        setattr(lot, field, value)
                    lot.version += 1
                else:
                    requested, purpose = fields["quantity"], fields["purpose"]
                    if purpose == source.purpose:
                        raise ValueError("Select a different purpose")
                    change = debit_stock(source, requested, unit, allow_full_asset=True)
                    if change.full:
                        source.purpose = purpose
                    else:
                        change.apply(source)
                        changed.append("quantity")
                        result = Placement(group_id=group_id, id=uuid7(), item_id=source.item_id,
                                           container_id=source.container_id, location_id=source.location_id,
                                           location_note=source.location_note, notes=source.notes,
                                           quantity=storage_amount(requested), quantity_unit=unit,
                                           lot_id=source.lot_id, purpose=purpose,
                                           **carried_columns(source))
                        session.add(result)
                source.version += 1
                session.flush()
                if result is not source:
                    copy_detail_values(session, source, result)
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type="placement", subject_id=source.id,
                                details={"itemId": str(source.item_id), "fields": changed,
                                         "version": source.version})
                if result is not source:
                    append_activity(session, account_id=account_id, kind="metadata_changed",
                                    subject_type="placement", subject_id=result.id,
                                    details={"itemId": str(result.item_id), "fields": ["purpose", "quantity"],
                                             "version": result.version})
                return {**stock_details_record(result, lot),
                        "quantity": receipt_amount(stored_quantity(result.quantity, unit))}
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def _asset_transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _asset_placement(self, session, group_id, placement_id):
        """The locked segment, after its Type: a batch, an asset or a split needs both."""
        seen = session.execute(select(Placement.item_id, Placement.version).where(
            Placement.group_id == group_id, Placement.id == placement_id)).one_or_none()
        if seen is None:
            return None
        share_types(session, group_id, [seen.item_id])
        placement = lock_rows(session, Placement, group_id, [placement_id])[placement_id]
        # On MariaDB the read above fixes what later plain reads see, such as the
        # values that a split copies. So refuse a change made while this waited.
        if placement is not None and placement.version != seen.version:
            raise InventoryVersionMismatch("Inventory version changed")
        return placement

    def set_asset_purchase(self, placement_id: UUID, payload: Mapping, *, account_id: UUID,
                           group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, placement_id, expected_version)
        fields = normalize_asset_purchase(payload)
        try:
            with self._asset_transaction(group_id) as session:
                placement = self._asset_placement(session, group_id, placement_id)
                if placement is None:
                    raise InventoryNotFound("Inventory not found")
                if placement.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if placement.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                require_basis(catalogue_basis(session, group_id, placement.item_id), "count")
                if placement.quantity != 1 or placement.lot_id is not None:
                    raise ValueError("Purchase details require exactly one non-lot recorded unit")
                created_asset = placement.asset_id is None
                if created_asset:
                    # Explicit purchase save, not a read: establish identity atomically.
                    asset = IndividualAsset(group_id=group_id, id=uuid7(), item_id=placement.item_id)
                    session.add(asset)
                    session.flush()
                    placement.asset_id = asset.id
                    # A newly created identity cannot have an existing purchase.
                    # Querying here would autoflush the dirty placement, advancing
                    # its ORM version before the explicit increment below.
                    purchase = None
                else:
                    purchase = session.scalar(select(AssetPurchase).where(
                        AssetPurchase.group_id == group_id, AssetPurchase.asset_id == placement.asset_id,
                    ).with_for_update())
                if purchase is None:
                    purchase = AssetPurchase(group_id=group_id, id=uuid7(), asset_id=placement.asset_id, **fields)
                    session.add(purchase)
                else:
                    for field, value in fields.items():
                        setattr(purchase, field, value)
                placement.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type="placement", subject_id=placement.id,
                                details={"itemId": str(placement.item_id), "fields": ["individualAsset", "assetPurchase"] if created_asset else ["assetPurchase"],
                                         "version": placement.version})
                return asset_purchase_record(placement, purchase)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def set_purchase_warranty(self, placement_id: UUID, selection: Mapping | None, *, account_id: UUID,
                              group_id: UUID, expected_version: int | None = None) -> dict:
        """Internal explicit select/replace/clear on an existing individual purchase.

        Ordinary purchase edits never touch this relation. No HTTP exposure yet.
        A future atomic purchase-and-policy flow can reuse these locked semantics.
        """
        self._authorize(account_id, group_id, placement_id, expected_version)
        if selection is not None:
            if not isinstance(selection, Mapping) or set(selection) != {"policyId", "policyVersion"}:
                raise ValueError("Select a policy ID and version explicitly")
            policy_id = parse_body_uuid(selection["policyId"], "policyId")
            policy_version = selection["policyVersion"]
            require_expected_version(policy_version)
        try:
            with self._asset_transaction(group_id) as session:
                placement = self._asset_placement(session, group_id, placement_id)
                if placement is None:
                    raise InventoryNotFound("Inventory not found")
                if placement.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if placement.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                require_basis(catalogue_basis(session, group_id, placement.item_id), "count")
                if placement.quantity != 1 or placement.asset_id is None:
                    raise ValueError("Warranty policy requires an individual purchase")
                purchase = session.scalar(select(AssetPurchase).where(
                    AssetPurchase.group_id == group_id, AssetPurchase.asset_id == placement.asset_id,
                ).with_for_update())
                if purchase is None:
                    raise ValueError("Record purchase details before selecting a policy")
                snapshot = session.scalar(select(PurchaseWarrantySnapshot).where(
                    PurchaseWarrantySnapshot.group_id == group_id,
                    PurchaseWarrantySnapshot.purchase_id == purchase.id,
                ).with_for_update())
                current_version = None
                if selection is None:
                    if snapshot is not None:
                        session.delete(snapshot)
                    snapshot = None
                else:
                    policy = session.scalar(select(WarrantyPolicy).where(
                        WarrantyPolicy.group_id == group_id, WarrantyPolicy.id == policy_id,
                    ).with_for_update())
                    if policy is None:
                        raise InventoryNotFound("Inventory not found")
                    if policy.version != policy_version:
                        raise InventoryVersionMismatch("Warranty policy version changed")
                    current_version = policy.version
                    fields = {attr: getattr(policy, attr) for attr in POLICY_FIELDS.values()}
                    fields.update(policy_id=policy.id, policy_version=policy.version)
                    if snapshot is None:
                        snapshot = PurchaseWarrantySnapshot(group_id=group_id, purchase_id=purchase.id, **fields)
                        session.add(snapshot)
                    else:
                        for field, value in fields.items():
                            setattr(snapshot, field, value)
                placement.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type="placement", subject_id=placement.id,
                                details={"itemId": str(placement.item_id), "fields": ["assetPurchase"],
                                         "version": placement.version})
                return purchase_warranty_record(placement, purchase, snapshot, current_version)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def set_placement_asset(self, placement_id: UUID, payload: Mapping, *, account_id: UUID,
                            group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, placement_id, expected_version)
        if not isinstance(payload, Mapping) or set(payload) not in (
            {"serialNumber", "modelNumber"}, {"serialNumber", "modelNumber", "identifyOne"}
        ):
            raise ValueError("Both asset fields are required")
        identify_one = "identifyOne" in payload
        if identify_one and payload["identifyOne"] is not True:
            raise ValueError("Identify one requires explicit true")
        serial = normalize_text(payload["serialNumber"], "serialNumber", 200, optional=True)
        model = normalize_text(payload["modelNumber"], "modelNumber", 200, optional=True)
        try:
            with self._asset_transaction(group_id) as session:
                placement = self._asset_placement(session, group_id, placement_id)
                if placement is None:
                    raise InventoryNotFound("Inventory not found")
                if placement.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if placement.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                require_basis(catalogue_basis(session, group_id, placement.item_id), "count")
                if placement.lot_id is not None:
                    raise ValueError("Lot stock cannot be converted to an individual asset")
                if identify_one:
                    if placement.quantity <= 1 or placement.asset_id is not None:
                        raise ValueError("Identify one requires grouped stock")
                    # This is a same-location partition, not an acquisition or move.
                    # Flush the locked source exactly once before inserting the new unit.
                    placement.quantity -= 1
                    placement.version += 1
                    session.flush()
                    asset = IndividualAsset(group_id=group_id, id=uuid7(), item_id=placement.item_id,
                                            serial_number=serial, model_number=model)
                    session.add(asset)
                    session.flush()
                    unit = Placement(group_id=group_id, id=uuid7(), item_id=placement.item_id,
                                     container_id=placement.container_id, location_id=placement.location_id,
                                     location_note=placement.location_note, notes=placement.notes,
                                     quantity=1, asset_id=asset.id, purpose=placement.purpose,
                                     **carried_columns(placement))
                    session.add(unit)
                    session.flush()
                    copy_detail_values(session, placement, unit)
                    append_activity(session, account_id=account_id, kind="metadata_changed",
                                    subject_type="placement", subject_id=placement.id,
                                    details={"itemId": str(placement.item_id), "fields": ["quantity", "identifyOne"],
                                             "version": placement.version})
                    append_activity(session, account_id=account_id, kind="metadata_changed",
                                    subject_type="placement", subject_id=unit.id,
                                    details={"itemId": str(unit.item_id), "fields": ["asset", "identifyOne"],
                                             "version": unit.version})
                    return placement_asset_record(unit, asset)
                if placement.quantity != 1:
                    raise ValueError("Asset requires exactly one recorded unit")
                if placement.asset_id is None:
                    asset = IndividualAsset(group_id=group_id, id=uuid7(), item_id=placement.item_id,
                                            serial_number=serial, model_number=model)
                    session.add(asset)
                    session.flush()
                    placement.asset_id = asset.id
                else:
                    asset = session.scalar(select(IndividualAsset).where(
                        IndividualAsset.group_id == group_id, IndividualAsset.item_id == placement.item_id,
                        IndividualAsset.id == placement.asset_id,
                    ).with_for_update())
                    if asset is None:
                        raise InventoryNotFound("Inventory not found")
                    asset.serial_number = serial
                    asset.model_number = model
                placement.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type="placement", subject_id=placement.id,
                                details={"itemId": str(placement.item_id), "fields": ["asset"],
                                         "version": placement.version})
                return placement_asset_record(placement, asset)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def update_item_text(self, item_id: UUID, payload: Mapping, *, account_id: UUID,
                         group_id: UUID, expected_version: int | None = None) -> dict:
        """Ordinary household text, independent of stock and legacy attributes."""
        self._authorize(account_id, group_id, item_id, expected_version)
        if not isinstance(payload, Mapping) or not payload or set(payload) - {"description", "notes"}:
            raise ValueError("Invalid catalogue text update")
        fields = {key: normalize_text(value, key, 500, optional=True)
                  for key, value in payload.items()}
        return self._update(CatalogueItem, item_id, group_id, expected_version, fields,
                            catalogue_text_record, account_id, "catalogueItem")

    def update_container_details(self, container_id: UUID, payload: Mapping, *, account_id: UUID,
                                 group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, container_id, expected_version)
        allowed = {"label", "description"} | set(CONTAINER_DETAIL_FIELDS)
        if not isinstance(payload, Mapping) or not payload or set(payload) - allowed:
            raise ValueError("Invalid container details body")
        fields = normalize_container_details(payload)
        for name, limit in (("label", 200), ("description", 2000)):
            if name in payload:
                fields[name] = normalize_text(payload[name], name, limit, optional=True)
        return self._update(Container, container_id, group_id, expected_version, fields, container_record, account_id, "container")

    def relocate_container(self, container_id: UUID, payload: Mapping, *, account_id: UUID,
                           group_id: UUID, expected_version: int | None = None,
                           idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id, container_id, expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"locationId"}:
            raise ValueError("Container relocation requires only locationId")
        location_id = parse_body_uuid(payload["locationId"], "locationId")
        key = normalize_idempotency_key(idempotency_key)
        normalized = {"containerId": str(container_id), "locationId": str(location_id),
                      "expectedVersion": expected_version}
        try:
            with self._metadata_transaction(group_id) as session:
                def relocate():
                    box = session.scalar(select(Container).where(
                        Container.group_id == group_id, Container.id == container_id,
                    ))
                    if box is None:
                        raise InventoryNotFound("Inventory not found")
                    if box.version != expected_version:
                        raise InventoryVersionMismatch("Inventory version changed")
                    if session.scalar(select(Location.id).where(
                        Location.group_id == group_id, Location.id == location_id,
                    )) is None:
                        raise InventoryNotFound("Inventory not found")
                    if box.location_id == location_id:
                        raise ContainerRelocationConflict("Container is already at the destination")
                    if box.version == MAX_VERSION:
                        raise OverflowError("Inventory version exhausted")
                    previous_location = box.location_id
                    box.location_id = location_id
                    box.version += 1
                    session.flush()
                    append_activity(session, account_id=account_id, kind="move",
                                    subject_type="container", subject_id=box.id,
                                    details={"fromLocationId": optional_id(previous_location),
                                             "toLocationId": str(location_id), "version": box.version})
                    return container_record(box)
                result = create_once(session, account_id=account_id, operation="relocateContainer",
                                     key=key, payload=normalized, create=relocate)
                return container_snapshot(result)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def confirm_container_location(self, container_id: UUID, payload: Mapping, *,
                                   account_id: UUID, group_id: UUID,
                                   expected_version: int | None = None,
                                   idempotency_key: str | None = None) -> dict:
        """Explicit physical sighting; neither move nor contents verification."""
        self._authorize(account_id, group_id, container_id, expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"locationId"}:
            raise ValueError("Physical confirmation requires only locationId")
        location_id = parse_body_uuid(payload["locationId"], "locationId")
        key = normalize_idempotency_key(idempotency_key)
        normalized = {"containerId": str(container_id), "locationId": str(location_id),
                      "expectedVersion": expected_version}
        try:
            with self._metadata_transaction(group_id) as session:
                def confirm():
                    box = session.scalar(select(Container).where(
                        Container.group_id == group_id, Container.id == container_id,
                    ))
                    if box is None:
                        raise InventoryNotFound("Inventory not found")
                    if box.version != expected_version:
                        raise InventoryVersionMismatch("Inventory version changed")
                    if session.scalar(select(Location.id).where(
                        Location.group_id == group_id, Location.id == location_id,
                    )) is None:
                        raise InventoryNotFound("Inventory not found")
                    if box.location_id != location_id:
                        raise ContainerRelocationConflict("Container is not at the selected location")
                    if box.version == MAX_VERSION:
                        raise OverflowError("Inventory version exhausted")
                    # Participate in the same optimistic concurrency boundary
                    # as moves. A concurrent move cannot confirm a stale location.
                    box.version += 1
                    session.flush()
                    event = append_activity(
                        session, account_id=account_id, kind="physical_confirm",
                        subject_type="container", subject_id=box.id,
                        details={"locationId": str(location_id), "version": box.version},
                    )
                    return {"container": container_record(box), "activity": activity_record(event)}
                result = create_once(session, account_id=account_id, operation="confirmContainerLocation",
                                     key=key, payload=normalized, create=confirm)
                return {**result, "container": container_snapshot(result["container"])}
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    def _update(self, model, record_id, group_id, expected_version, fields, mapper,
                account_id, subject_type):
        try:
            with self._metadata_transaction(group_id) as session:
                record = session.scalar(select(model).where(
                    model.group_id == group_id, model.id == record_id,
                ))
                if record is None:
                    raise InventoryNotFound("Inventory not found")
                if record.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if record.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                for field, value in fields.items():
                    setattr(record, field, value)
                # Explicitly advance even for a no-op PATCH. SQLAlchemy's
                # version_id_col includes the old version in the UPDATE
                # predicate and raises StaleDataError if a competing edit won.
                record.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                                subject_type=subject_type, subject_id=record.id,
                                details={"version": record.version, "fields": sorted(fields)})
                return mapper(record)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
