"""Shared ordinary inventory read queries for MariaDB and PostgreSQL.

The reader receives an already scoped transaction; no client identity or
authorization decisions are accepted here. HTTP envelopes remain the job of
the future API adapter using the GroundCore package.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Generic, NamedTuple, TypeVar
from uuid import UUID

from sqlalchemy import Text, and_, cast, func, or_, select, tuple_
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session, undefer

from .models import CatalogueItem, Container, Location, Placement, InventoryActivity, MediaAsset, MediaLink, IndividualAsset, AssetPurchase, WarrantyPolicy, PurchaseWarrantySnapshot, StockLot, TypeBarcode, TypeDetailDefinition, PlacementDetailValue

from .detail_columns import is_barcode
from .quantity_column import project_storage_amount

T = TypeVar("T")


@dataclass(frozen=True)
class Page(Generic[T]):
    """Internal query result, not a replacement for GroundCore's envelope."""
    items: tuple[T, ...]
    total_count: int
    page: int
    page_size: int


class GroupSegment(NamedTuple):
    """One segment as display grouping sees it."""
    id: UUID
    item_id: UUID
    container_id: UUID | None
    location_id: UUID | None
    quantity: int | Decimal
    quantity_unit: str
    purpose: str | None
    version: int


class SegmentFacts(NamedTuple):
    """One segment with everything recorded about it besides its details."""
    placement: Placement
    asset: IndividualAsset | None
    lot: StockLot | None
    purchase: AssetPurchase | None
    warranty: PurchaseWarrantySnapshot | None
    policy_version: int | None


@dataclass(frozen=True)
class SearchMatch:
    item: CatalogueItem
    placement: Placement
    container: Container | None


class InventoryReader:
    """Internal read operations scoped by an already authorized household.

    `all_barcodes` lets barcode and number searches find a Type by any of its
    barcodes. Off by default: readers that never opted in to the Type details
    (hosted contract, paused costing) search upc alone, as before 0038.
    """

    def __init__(self, session: Session, *, all_barcodes: bool = False):
        self._all_barcodes = all_barcodes
        self._session = session
        self._group = session.info.get("boxtrack_group_id")
        if self._group is None or not session.in_transaction():
            raise ValueError("Inventory requires a scoped transaction")
        self._transaction = session.get_transaction()

    def locations(self, *, page: int = 1, page_size: int = 50,
                  query: str | None = None) -> Page[Location]:
        if query is None:
            return self._list(Location, page, page_size)
        self._check_scope()
        self._validate_page(page, page_size)
        if not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip():
            raise ValueError("Search query must contain 1 to 200 characters")
        statement = select(Location).where(
            Location.group_id == self._group,
            Location.name.icontains(query.strip(), autoescape=True, escape="!"),
        ).order_by(Location.id)
        return self._page(statement, page, page_size)

    def containers(self, *, page: int = 1, page_size: int = 50,
                   query: str | None = None) -> Page[Container]:
        if query is None:
            return self._list(Container, page, page_size)
        self._check_scope()
        self._validate_page(page, page_size)
        if not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip():
            raise ValueError("Search query must contain 1 to 200 characters")
        fields = (Container.label, Container.description, Container.container_type,
                  Container.relative_size, Container.body_color, Container.lid_color,
                  Container.stored_for)
        statement = select(Container).where(
            Container.group_id == self._group,
            or_(*(field.icontains(query.strip(), autoescape=True, escape="!") for field in fields)),
        ).order_by(Container.id)
        return self._page(statement, page, page_size)

    def location_containers(self, location_id: UUID, *, page: int = 1,
                            page_size: int = 50) -> Page[Container] | None:
        self._check_scope()
        self._validate_page(page, page_size)
        if self.location(location_id) is None:
            return None
        statement = select(Container).where(
            Container.group_id == self._group, Container.location_id == location_id,
        ).order_by(Container.id)
        return self._page(statement, page, page_size)

    def _barcode_predicate(self, codes: tuple[str, ...]):
        """Any of these exact barcodes; several Types may share one."""
        if not codes or not all(is_barcode(code) for code in codes):
            raise ValueError("Barcode must be 1 to 64 ASCII digits")
        if not self._all_barcodes:
            return or_(*(and_(CatalogueItem.upc == code, func.length(CatalogueItem.upc) == len(code)) for code in codes))
        return self._has_barcode(or_(*(TypeBarcode.code == code for code in codes)))

    def _has_barcode(self, predicate):
        return CatalogueItem.id.in_(select(TypeBarcode.type_id).where(
            TypeBarcode.group_id == self._group, predicate))

    def _text_matches(self, query: str, fields):
        """Literal substring search. With `all_barcodes`, a digits-only query also
        finds a Type by any of its barcodes; upc still finds other text."""
        found = [field.icontains(query, autoescape=True, escape="!") for field in fields]
        if self._all_barcodes and is_barcode(query):
            found.append(self._has_barcode(TypeBarcode.code.contains(query)))
        return or_(*found)

    def catalogue_by_barcode(self, *codes: str, page: int = 1,
                             page_size: int = 50) -> Page[CatalogueItem]:
        self._check_scope()
        statement = select(CatalogueItem).where(
            CatalogueItem.group_id == self._group, self._barcode_predicate(codes),
        ).order_by(CatalogueItem.id)
        return self._page(statement, page, page_size)

    def stock_by_barcode(self, *codes: str, page: int = 1,
                         page_size: int = 50) -> Page[SearchMatch]:
        self._check_scope()
        statement = (select(CatalogueItem, Placement, Container)
            .select_from(Placement)
            .join(CatalogueItem, and_(CatalogueItem.group_id == Placement.group_id,
                                    CatalogueItem.id == Placement.item_id))
            .outerjoin(Container, and_(Container.group_id == Placement.group_id,
                                      Container.id == Placement.container_id))
            .where(Placement.group_id == self._group, Placement.quantity > 0,
                   self._barcode_predicate(codes))
            .order_by(Placement.id))
        return self._page(statement, page, page_size, search=True)

    def container_stock(self, container_id: UUID, *, page: int = 1,
                        page_size: int = 50) -> Page[SearchMatch] | None:
        self._check_scope()
        self._validate_page(page, page_size)
        if self.container(container_id) is None:
            return None
        statement = (select(CatalogueItem, Placement, Container)
            .select_from(Placement)
            .join(CatalogueItem, and_(CatalogueItem.group_id == Placement.group_id,
                                    CatalogueItem.id == Placement.item_id))
            .join(Container, and_(Container.group_id == Placement.group_id,
                                 Container.id == Placement.container_id))
            .where(Placement.group_id == self._group, Placement.container_id == container_id,
                   Placement.quantity > 0)
            .order_by(Placement.id))
        return self._page(statement, page, page_size, search=True)

    def catalogue_items(self, *, page: int = 1, page_size: int = 50,
                        query: str | None = None) -> Page[CatalogueItem]:
        if query is None:
            return self._list(CatalogueItem, page, page_size)
        self._check_scope()
        if not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip():
            raise ValueError("Search query must contain 1 to 200 characters")
        fields = (CatalogueItem.name, CatalogueItem.upc, CatalogueItem.category)
        statement = select(CatalogueItem).where(
            CatalogueItem.group_id == self._group,
            self._text_matches(query.strip(), fields),
        ).order_by(CatalogueItem.id)
        return self._page(statement, page, page_size)

    def type_barcodes(self, type_ids) -> dict[UUID, tuple[str, ...]]:
        """Barcodes per Type, first one first."""
        self._check_scope()
        found = defaultdict(list)
        for type_id, code in self._session.execute(select(TypeBarcode.type_id, TypeBarcode.code).where(
            TypeBarcode.group_id == self._group, TypeBarcode.type_id.in_(set(type_ids)),
        ).order_by(TypeBarcode.position, TypeBarcode.code)):
            found[type_id].append(code)
        return {type_id: tuple(codes) for type_id, codes in found.items()}

    def type_definitions(self, type_ids) -> dict[UUID, tuple[TypeDetailDefinition, ...]]:
        """Active detail definitions per Type, in position order."""
        self._check_scope()
        found = defaultdict(list)
        for row in self._session.scalars(select(TypeDetailDefinition).where(
            TypeDetailDefinition.group_id == self._group, TypeDetailDefinition.type_id.in_(set(type_ids)),
            TypeDetailDefinition.archived_at_ms.is_(None),
        ).order_by(TypeDetailDefinition.position, TypeDetailDefinition.key)):
            found[row.type_id].append(row)
        return {type_id: tuple(rows) for type_id, rows in found.items()}

    def type_version(self, type_id: UUID) -> int | None:
        self._check_scope()
        return self._session.scalar(select(CatalogueItem.version).where(
            CatalogueItem.group_id == self._group, CatalogueItem.id == type_id))

    def all_type_definitions(self, type_id: UUID, *, page: int = 1,
                             page_size: int = 50) -> Page[TypeDetailDefinition] | None:
        """Every definition of one Type: active ones in position order, then archived ones."""
        self._check_scope()
        self._validate_page(page, page_size)
        if self.type_version(type_id) is None:
            return None
        row = TypeDetailDefinition
        return self._page(select(row).where(row.group_id == self._group, row.type_id == type_id).order_by(
            row.archived_at_ms.is_not(None), row.position, row.key), page, page_size)

    def detail_values(self, placement_ids) -> dict[UUID, tuple[tuple[PlacementDetailValue, TypeDetailDefinition], ...]]:
        """Every recorded value of one page of segments, archived ones included."""
        self._check_scope()
        found = defaultdict(list)
        for value, definition in self._session.execute(select(PlacementDetailValue, TypeDetailDefinition).join(
            TypeDetailDefinition, and_(TypeDetailDefinition.group_id == PlacementDetailValue.group_id,
                                       TypeDetailDefinition.id == PlacementDetailValue.definition_id),
        ).where(PlacementDetailValue.group_id == self._group, PlacementDetailValue.placement_id.in_(set(placement_ids)),
        ).order_by(TypeDetailDefinition.position, TypeDetailDefinition.key)):
            found[value.placement_id].append((value, definition))
        return {placement_id: tuple(rows) for placement_id, rows in found.items()}

    def segments_beside(self, placements) -> tuple[GroupSegment, ...]:
        """Current stock with the same Type and the same Place as any of these.
        Only what grouping needs of each, because a group has no size limit."""
        self._check_scope()
        boxed = {(row.item_id, row.container_id) for row in placements if row.container_id is not None}
        loose = {(row.item_id, row.location_id) for row in placements
                 if row.container_id is None and row.location_id is not None}
        nowhere = {row.item_id for row in placements if row.container_id is None and row.location_id is None}
        places = []
        if boxed:
            places.append(tuple_(Placement.item_id, Placement.container_id).in_(boxed))
        # A box overrides a legacy redundant location, so these need no box.
        if loose:
            places.append(and_(Placement.container_id.is_(None),
                               tuple_(Placement.item_id, Placement.location_id).in_(loose)))
        if nowhere:
            places.append(and_(Placement.container_id.is_(None), Placement.location_id.is_(None),
                               Placement.item_id.in_(nowhere)))
        rows = self._session.execute(select(
            Placement.id, Placement.item_id, Placement.container_id, Placement.location_id,
            Placement.quantity, Placement.quantity_unit, Placement.purpose, Placement.version,
        ).where(Placement.group_id == self._group, Placement.quantity > 0, or_(*places)))
        return tuple(GroupSegment(row_id, item, box, room, project_storage_amount(amount, unit), unit, purpose, version)
                     for row_id, item, box, room, amount, unit, purpose, version in rows)

    def splitting_values(self, placement_ids, definition_ids) -> dict[UUID, tuple]:
        """Values of these definitions alone: never the long text or archived
        values that grouping does not use."""
        self._check_scope()
        if not definition_ids:
            return {}
        found, value, ids = defaultdict(list), PlacementDetailValue, list(placement_ids)
        for start in range(0, len(ids), 1000):  # bounded IN lists
            for row in self._session.execute(select(
                value.placement_id, value.definition_id, value.kind, value.text_value, value.number_value,
                value.date_value, value.bool_value, value.choice_keys,
            ).where(value.group_id == self._group, value.definition_id.in_(definition_ids),
                    value.placement_id.in_(ids[start:start + 1000]))):
                found[row.placement_id].append(row)
        return {placement_id: tuple(rows) for placement_id, rows in found.items()}

    def legacy_media(self, resource_id: UUID, *, item: bool):
        self._check_scope()
        model = CatalogueItem if item else Location
        target = MediaLink.item_id if item else MediaLink.location_id
        rows = self._session.execute(select(model, MediaAsset, MediaLink.position)
            .outerjoin(MediaLink, and_(MediaLink.group_id == model.group_id,
                                      target == model.id, MediaLink.audience_id == UUID(int=0),
                                      MediaLink.position <= (4 if item else 1)))
            .outerjoin(MediaAsset, and_(MediaAsset.group_id == MediaLink.asset_group_id,
                                       MediaAsset.id == MediaLink.media_id,
                                       MediaAsset.visibility.in_(('household', 'system')),
                                       MediaAsset.system_key.is_(None)))
            .where(model.group_id == self._group, model.id == resource_id)
            .order_by(MediaLink.position)).all()
        if not rows:
            return None
        return rows[0][0], tuple((asset, position) for _, asset, position in rows if asset is not None)

    def asset_purchase(self, placement_id: UUID):
        self._check_scope()
        return self._session.execute(select(Placement, AssetPurchase).outerjoin(
            AssetPurchase, and_(AssetPurchase.group_id == Placement.group_id,
                                AssetPurchase.asset_id == Placement.asset_id),
        ).where(Placement.group_id == self._group, Placement.id == placement_id)).one_or_none()

    def store_spellings(self) -> tuple[tuple[str, int], ...]:
        """Every store text on purchases and on stock, used-up stock included,
        with how many records have it. A text on both is returned twice."""
        self._check_scope()
        found = []
        for column in (AssetPurchase.store, Placement.purchase_store):
            # By its bytes: MariaDB's default collation would count "Café",
            # "CAFE" and "cafe " as one, under any of the three spellings.
            exact = cast(column, Text().with_variant(mysql.BINARY(), "mysql", "mariadb"))
            found.extend(self._session.execute(select(func.min(column), func.count()).where(
                column.class_.group_id == self._group, column.is_not(None)).group_by(exact)).tuples())
        return tuple(found)

    def stock_details(self, placement_id: UUID):
        self._check_scope()
        return self._session.execute(select(Placement, StockLot).outerjoin(
            StockLot, and_(StockLot.group_id == Placement.group_id,
                           StockLot.item_id == Placement.item_id,
                           StockLot.id == Placement.lot_id),
        ).where(Placement.group_id == self._group, Placement.id == placement_id)).one_or_none()

    def purchase_warranty(self, placement_id: UUID):
        self._check_scope()
        # One statement for placement version, acquisition, frozen terms and
        # current definition version; never recompute from the mutable policy.
        return self._session.execute(select(Placement, AssetPurchase, PurchaseWarrantySnapshot,
                                            WarrantyPolicy.version).outerjoin(
            AssetPurchase, and_(AssetPurchase.group_id == Placement.group_id,
                                AssetPurchase.asset_id == Placement.asset_id),
        ).outerjoin(
            PurchaseWarrantySnapshot, and_(PurchaseWarrantySnapshot.group_id == AssetPurchase.group_id,
                                           PurchaseWarrantySnapshot.purchase_id == AssetPurchase.id),
        ).outerjoin(
            WarrantyPolicy, and_(WarrantyPolicy.group_id == PurchaseWarrantySnapshot.group_id,
                                 WarrantyPolicy.id == PurchaseWarrantySnapshot.policy_id),
        ).where(Placement.group_id == self._group, Placement.id == placement_id)).one_or_none()

    def placement_asset(self, placement_id: UUID):
        self._check_scope()
        # Read version and metadata together, not across separate snapshots.
        return self._session.execute(select(Placement, IndividualAsset).outerjoin(
            IndividualAsset, and_(IndividualAsset.group_id == Placement.group_id,
                                  IndividualAsset.item_id == Placement.item_id,
                                  IndividualAsset.id == Placement.asset_id),
        ).where(Placement.group_id == self._group, Placement.id == placement_id)).one_or_none()

    def segment_facts(self, placement_ids) -> tuple[SegmentFacts, ...]:
        """What stock_details, placement_asset and purchase_warranty read of one
        segment, for several at once and by ascending ID."""
        self._check_scope()
        return tuple(SegmentFacts(*row) for row in self._session.execute(select(
            Placement, IndividualAsset, StockLot, AssetPurchase, PurchaseWarrantySnapshot, WarrantyPolicy.version,
        ).outerjoin(
            IndividualAsset, and_(IndividualAsset.group_id == Placement.group_id,
                                  IndividualAsset.item_id == Placement.item_id,
                                  IndividualAsset.id == Placement.asset_id),
        ).outerjoin(
            StockLot, and_(StockLot.group_id == Placement.group_id,
                           StockLot.item_id == Placement.item_id,
                           StockLot.id == Placement.lot_id),
        ).outerjoin(
            AssetPurchase, and_(AssetPurchase.group_id == Placement.group_id,
                                AssetPurchase.asset_id == Placement.asset_id),
        ).outerjoin(
            PurchaseWarrantySnapshot, and_(PurchaseWarrantySnapshot.group_id == AssetPurchase.group_id,
                                           PurchaseWarrantySnapshot.purchase_id == AssetPurchase.id),
        ).outerjoin(
            WarrantyPolicy, and_(WarrantyPolicy.group_id == PurchaseWarrantySnapshot.group_id,
                                 WarrantyPolicy.id == PurchaseWarrantySnapshot.policy_id),
        ).where(Placement.group_id == self._group, Placement.id.in_(set(placement_ids)),
        ).order_by(Placement.id)))

    def item_information(self, item_id: UUID, *, canonical_quantities=False):
        self._check_scope()
        # Read both text fields with the version in one statement; do not
        # mix deferred text from a later concurrent catalogue update.
        item = self._session.scalar(select(CatalogueItem).options(
            undefer(CatalogueItem.description), undefer(CatalogueItem.notes),
        ).where(CatalogueItem.group_id == self._group, CatalogueItem.id == item_id))
        if item is None:
            return None
        quantity, count = self._session.execute(select(
            func.coalesce(func.sum(Placement.quantity), 0), func.count(),
        ).where(Placement.group_id == self._group, Placement.item_id == item_id)).one()
        # V1 reader must never truncate a fractional sum or emit a Decimal
        # as if it were a counted balance. V2 will explicitly project totals.
        if item.quantity_unit != "count" and not canonical_quantities:
            raise ValueError("Measured aggregate requires a newer inventory contract")
        return item, project_storage_amount(quantity, item.quantity_unit, aggregate=True), count

    def placement_information(self, placement_id: UUID) -> SearchMatch | None:
        """One exact placement and its current ordinary catalogue/box context."""
        self._check_scope()
        statement = (select(CatalogueItem, Placement, Container)
            .select_from(Placement)
            .join(CatalogueItem, and_(CatalogueItem.group_id == Placement.group_id,
                                    CatalogueItem.id == Placement.item_id))
            .outerjoin(Container, and_(Container.group_id == Placement.group_id,
                                       Container.id == Placement.container_id))
            .where(Placement.group_id == self._group, Placement.id == placement_id))
        row = self._session.execute(statement).one_or_none()
        return SearchMatch(*row) if row is not None else None

    def stock_view(self, *, purpose=None, expires_by=None, unknown_expiry=False,
                   query=None, barcode=None, container_id=None, item_id=None,
                   page=1, page_size=50):
        """One row per positive placement, with a scoped optional lot join."""
        self._check_scope()
        self._validate_page(page, page_size)
        if purpose not in (None, "household", "sale", "unassigned"):
            raise ValueError("Invalid stock purpose")
        if (expires_by is not None and type(expires_by) is not date) or (unknown_expiry and expires_by is not None):
            raise ValueError("Invalid expiry filter")
        if query is not None and (not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip()):
            raise ValueError("Invalid search query")
        if barcode is not None and not is_barcode(barcode):
            raise ValueError("Invalid barcode")
        if container_id is not None and self.container(container_id) is None:
            return None
        if item_id is not None and self._session.scalar(select(CatalogueItem.id).where(
            CatalogueItem.group_id == self._group, CatalogueItem.id == item_id,
        )) is None:
            return None
        statement = (select(CatalogueItem, Placement, Container, StockLot)
            .select_from(Placement)
            .join(CatalogueItem, and_(CatalogueItem.group_id == Placement.group_id,
                                    CatalogueItem.id == Placement.item_id))
            .outerjoin(Container, and_(Container.group_id == Placement.group_id,
                                       Container.id == Placement.container_id))
            .outerjoin(StockLot, and_(StockLot.group_id == Placement.group_id,
                                      StockLot.item_id == Placement.item_id,
                                      StockLot.id == Placement.lot_id))
            .where(Placement.group_id == self._group, Placement.quantity > 0))
        if purpose == "unassigned":
            statement = statement.where(Placement.purpose.is_(None))
        elif purpose is not None:
            statement = statement.where(Placement.purpose == purpose)
        if unknown_expiry:
            statement = statement.where(StockLot.expires_on.is_(None))
        elif expires_by is not None:
            statement = statement.where(StockLot.expires_on <= expires_by)
        if query is not None:
            fields = (CatalogueItem.name, CatalogueItem.category, StockLot.batch_code, Container.label)
            statement = statement.where(or_(*(field.icontains(query.strip(), autoescape=True, escape="!") for field in fields)))
        if barcode is not None:
            statement = statement.where(self._has_barcode(TypeBarcode.code == barcode)
                                        if self._all_barcodes else CatalogueItem.upc == barcode)
        if container_id is not None:
            statement = statement.where(Placement.container_id == container_id)
        if item_id is not None:
            statement = statement.where(Placement.item_id == item_id)
        count = self._session.scalar(select(func.count()).select_from(statement.subquery()))
        window = statement.order_by(StockLot.expires_on.is_(None), StockLot.expires_on, Placement.id).offset((page - 1) * page_size).limit(page_size)
        return Page(tuple(self._session.execute(window)), count, page, page_size)

    def item_placements(self, item_id: UUID, *, page: int = 1,
                        page_size: int = 50) -> Page[SearchMatch] | None:
        self._check_scope()
        if self._session.scalar(select(CatalogueItem.id).where(
            CatalogueItem.group_id == self._group, CatalogueItem.id == item_id,
        )) is None:
            return None
        statement = (select(CatalogueItem, Placement, Container)
            .select_from(Placement)
            .join(CatalogueItem, and_(CatalogueItem.group_id == Placement.group_id,
                                    CatalogueItem.id == Placement.item_id))
            .outerjoin(Container, and_(Container.group_id == Placement.group_id,
                                       Container.id == Placement.container_id))
            .where(Placement.group_id == self._group, Placement.item_id == item_id)
            .order_by(Placement.id))
        return self._page(statement, page, page_size, search=True)

    def warranty_policies(self, *, page: int = 1, page_size: int = 50,
                          query: str | None = None) -> Page[WarrantyPolicy]:
        if query is None:
            return self._list(WarrantyPolicy, page, page_size)
        self._check_scope()
        self._validate_page(page, page_size)
        if not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip():
            raise ValueError("Search query must contain 1 to 200 characters")
        statement = select(WarrantyPolicy).where(
            WarrantyPolicy.group_id == self._group,
            WarrantyPolicy.name.icontains(query.strip(), autoescape=True, escape="!"),
        ).order_by(WarrantyPolicy.id)
        return self._page(statement, page, page_size)

    def warranty_policy(self, policy_id: UUID) -> WarrantyPolicy | None:
        self._check_scope()
        return self._session.scalar(select(WarrantyPolicy).where(
            WarrantyPolicy.group_id == self._group, WarrantyPolicy.id == policy_id,
        ))

    def location(self, location_id: UUID) -> Location | None:
        self._check_scope()
        return self._session.scalar(select(Location).where(
            Location.group_id == self._group, Location.id == location_id,
        ))

    def container(self, container_id: UUID) -> Container | None:
        self._check_scope()
        return self._session.scalar(select(Container).where(
            Container.group_id == self._group, Container.id == container_id,
        ))

    def container_placements(self, container_id: UUID, *, page: int = 1,
                             page_size: int = 50) -> Page[Placement] | None:
        self._check_scope()
        self._validate_page(page, page_size)
        # Missing and foreign-household IDs are indistinguishable. An existing
        # empty container instead returns an empty page.
        if self.container(container_id) is None:
            return None
        statement = select(Placement).where(
            Placement.group_id == self._group, Placement.container_id == container_id,
        ).order_by(Placement.id)
        return self._page(statement, page, page_size)

    def search(self, query: str, *, page: int = 1,
               page_size: int = 50) -> Page[SearchMatch]:
        self._check_scope()
        self._validate_page(page, page_size)
        if not isinstance(query, str) or not 1 <= len(query) <= 200 or not query.strip():
            raise ValueError("Search query must contain 1 to 200 characters")
        query = query.strip()
        # Keep the established preview's literal, case-insensitive substring
        # semantics. SQLAlchemy binds values and escapes LIKE metacharacters.
        fields = (CatalogueItem.name, CatalogueItem.upc, CatalogueItem.category,
                  Container.label, Placement.location_note)
        statement = (
            select(CatalogueItem, Placement, Container)
            .select_from(Placement)
            .join(CatalogueItem, and_(
                CatalogueItem.group_id == Placement.group_id,
                CatalogueItem.id == Placement.item_id,
            ))
            .outerjoin(Container, and_(
                Container.group_id == Placement.group_id,
                Container.id == Placement.container_id,
            ))
            .where(
                Placement.group_id == self._group,
                self._text_matches(query, fields),
            )
            .order_by(Placement.id)
        )
        return self._page(statement, page, page_size, search=True)

    def activity(self, *, page: int = 1, page_size: int = 50) -> Page[InventoryActivity]:
        """Ordinary group history, newest server-recorded timestamp first."""
        self._check_scope()
        statement = select(InventoryActivity).where(
            InventoryActivity.group_id == self._group,
        ).order_by(InventoryActivity.occurred_at_ms.desc(), InventoryActivity.id.desc())
        return self._page(statement, page, page_size)

    def item_activity(self, item_id: UUID, *, page: int = 1,
                      page_size: int = 50, details: bool = False) -> Page[InventoryActivity] | None:
        """Known ordinary events for a current catalogue definition.

        `details` adds changes of Item details; off for readers that did not
        opt in to the Type details (#178).

        Match historical stock events by their recorded item reference,
        not by a join to current placements: undo can remove a placement.
        Unknown event kinds/operations are deliberately not projected.
        """
        self._check_scope()
        self._validate_page(page, page_size)
        if self._session.scalar(select(CatalogueItem.id).where(
            CatalogueItem.group_id == self._group, CatalogueItem.id == item_id,
        )) is None:
            return None
        event = InventoryActivity
        statement = select(event).where(
            event.group_id == self._group,
            or_(
                and_(event.subject_type == "catalogueItem", event.subject_id == item_id,
                     event.kind.in_(("created", "metadata_changed"))),
                and_(event.subject_type == "placement",
                     event.details["itemId"].as_string() == str(item_id),
                     or_(
                         event.kind == "move",
                         and_(event.kind == "contents_changed",
                              event.details["operation"].as_string().in_(
                                  ("acquire", "undo_acquire", "undo_transfer", "consume", "production_input", "production_output"))),
                         *([and_(event.kind == "metadata_changed",
                                 event.details["operation"].as_string().in_(("set_details", "undo_details")))] if details else []),
                     )),
            ),
        ).order_by(event.occurred_at_ms.desc(), event.id.desc())
        return self._page(statement, page, page_size)

    def container_activity(self, container_id: UUID, *, page: int = 1,
                           page_size: int = 50) -> Page[InventoryActivity] | None:
        self._check_scope()
        self._validate_page(page, page_size)
        if self.container(container_id) is None:
            return None
        statement = select(InventoryActivity).where(
            InventoryActivity.group_id == self._group,
            InventoryActivity.subject_type == "container",
            InventoryActivity.subject_id == container_id,
            InventoryActivity.kind.in_(("created", "metadata_changed", "move", "physical_confirm")),
        ).order_by(InventoryActivity.occurred_at_ms.desc(), InventoryActivity.id.desc())
        return self._page(statement, page, page_size)

    def container_confirmation(self, container_id: UUID) -> InventoryActivity | None:
        """Latest explicit sighting, only if no later location transition occurred.

        A move away and back invalidates the previous sighting. Metadata edits
        and stock changes do not invalidate location confirmation.
        """
        self._check_scope()
        # Use the per-container version embedded in controlled event details
        # rather than timestamp ordering for same-millisecond/concurrent events.
        # SQLAlchemy JSON integer extraction works on both supported engines.
        version = InventoryActivity.details["version"].as_integer()
        latest = self._session.scalar(select(InventoryActivity).where(
            InventoryActivity.group_id == self._group,
            InventoryActivity.subject_type == "container",
            InventoryActivity.subject_id == container_id,
            InventoryActivity.kind.in_(("move", "physical_confirm")),
        ).order_by(version.desc()).limit(1))
        if latest is not None and latest.kind == "physical_confirm":
            return latest
        return None

    def _check_scope(self):
        if (not self._session.in_transaction()
                or self._session.get_transaction() is not self._transaction
                or self._session.info.get("boxtrack_group_id") != self._group):
            raise RuntimeError("Inventory transaction is no longer scoped")

    @staticmethod
    def _validate_page(page: int, page_size: int):
        # Match generated cloud spec Page and PageSize. Reject bools and
        # non-integer values instead of silently coercing them.
        if (type(page) is not int or page < 1
                or type(page_size) is not int or not 1 <= page_size <= 200):
            raise ValueError("page must be >= 1 and page_size must be 1 to 200")

    def _list(self, model, page, page_size):
        self._check_scope()
        statement = select(model).where(
            model.group_id == self._group,
        ).order_by(model.id)
        return self._page(statement, page, page_size)

    def _page(self, statement, page, page_size, *, search=False):
        self._validate_page(page, page_size)
        count = self._session.scalar(
            select(func.count()).select_from(statement.order_by(None).subquery())
        )
        offset = (page - 1) * page_size
        if offset >= count:
            return Page((), count, page, page_size)
        window = statement.offset(offset).limit(page_size)
        if search:
            items = tuple(SearchMatch(*row) for row in self._session.execute(window))
        else:
            items = tuple(self._session.scalars(window))
        return Page(items, count, page, page_size)
