"""Recipe planning; never mutates stock."""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select, and_
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session, _cost_candidate_session
from services.boxtrack_persistence.models import (
    CatalogueItem, ProductionRecipe, RecipeRevision, RecipeComponent,
)
from .activity import append_activity
from .inventory_creates import ADD_PERMISSION
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION, MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .write_validation import authorize_write, normalize_text, normalize_idempotency_key, parse_body_uuid

from .production_pages import summary_page
from .stock_quantities import (
    requested_quantity, receipt_amount, storage_amount, stored_quantity, require_basis,
)
from .quantity_projections import normalized_production_quantity, canonical_recipe_response

MAX_COMPONENTS = 50


def normalize_recipe(payload, *, canonical_quantities=False):
    """Exact positive quantities; no guessed units, scaling or conversion."""
    if not isinstance(payload, Mapping) or set(payload) != {"name", "inputs", "outputs"}:
        raise ValueError("Expected complete recipe definition")
    result = {"name": normalize_text(payload["name"], "name", 200)}
    for direction in ("inputs", "outputs"):
        lines = payload[direction]
        if not isinstance(lines, list) or not 1 <= len(lines) <= MAX_COMPONENTS:
            raise ValueError("Recipe requires bounded nonempty inputs and outputs")
        normalized = {}
        for line in lines:
            if not isinstance(line, Mapping) or set(line) != {"itemId", "quantity"}:
                raise ValueError("Expected item and explicit quantity")
            item = str(parse_body_uuid(line["itemId"], "itemId"))
            if item in normalized:
                raise ValueError("Invalid quantity or repeated item in one direction")
            normalized[item] = receipt_amount(requested_quantity(line["quantity"], canonical=canonical_quantities))
        # Ordering is not a recipe term; canonicalize for receipt replay.
        result[direction] = [{"itemId": item, "quantity": quantity}
                             for item, quantity in sorted(normalized.items())]
    return result


def recipe_record(session, group_id, recipe_id, version):
    revision = session.get(RecipeRevision, (group_id, recipe_id, version))
    if revision is None:
        raise InventoryNotFound("Inventory not found")
    components = session.scalars(select(RecipeComponent).where(
        RecipeComponent.group_id == group_id, RecipeComponent.recipe_id == recipe_id,
        RecipeComponent.recipe_version == version,
    ).order_by(RecipeComponent.direction, RecipeComponent.item_id)).all()
    result = {"id": str(recipe_id), "version": version, "name": revision.name,
              "inputs": [], "outputs": []}
    for row in components:
        result[row.direction + "s"].append({"itemId": str(row.item_id),
            "quantity": receipt_amount(stored_quantity(row.quantity, row.quantity_unit))})
    return result


class ProductionRecipeService:
    """Household-scoped, append-only revisions with explicit optimistic writes."""

    def __init__(self, engine, *, check_access, check_permission, canonical_quantities=False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    @staticmethod
    def _summary(row):
        return {"id": str(row.recipe_id), "version": row.version, "name": row.name}

    def _read_scope(self, account_id, group_id):
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self._access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")

    def list(self, *, account_id, group_id, page=1, page_size=50, query=None):
        self._read_scope(account_id, group_id)
        with self._transaction(group_id) as session:
            statement = select(RecipeRevision).join(ProductionRecipe, and_(
                RecipeRevision.group_id == ProductionRecipe.group_id,
                RecipeRevision.recipe_id == ProductionRecipe.id,
                RecipeRevision.version == ProductionRecipe.version,
            )).where(RecipeRevision.group_id == group_id)
            if query is not None:
                query = normalize_text(query, "query", 200)
                statement = statement.where(RecipeRevision.name.icontains(query, autoescape=True, escape="!"))
            return summary_page(session, statement.order_by(RecipeRevision.recipe_id),
                                self._summary, page, page_size)

    def revisions(self, recipe_id, *, account_id, group_id, page=1, page_size=50):
        self._read_scope(account_id, group_id)
        _require_uuidv7(recipe_id, "recipe ID")
        with self._transaction(group_id) as session:
            if session.get(ProductionRecipe, (group_id, recipe_id)) is None:
                raise InventoryNotFound("Inventory not found")
            statement = select(RecipeRevision).where(
                RecipeRevision.group_id == group_id, RecipeRevision.recipe_id == recipe_id
            ).order_by(RecipeRevision.version.desc())
            return summary_page(session, statement, self._summary, page, page_size)

    def get(self, recipe_id, *, account_id, group_id, version=None):
        _require_uuidv7(recipe_id, "recipe ID")
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self._access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        if version is not None:
            require_expected_version(version)
        with self._transaction(group_id) as session:
            recipe = session.get(ProductionRecipe, (group_id, recipe_id))
            if recipe is None:
                raise InventoryNotFound("Inventory not found")
            result = recipe_record(session, group_id, recipe_id, recipe.version if version is None else version)
            return canonical_recipe_response(result) if self._canonical_quantities else result

    @staticmethod
    def _append(session, group_id, recipe, normalized):
        ids = {UUID(line["itemId"]) for key in ("inputs", "outputs") for line in normalized[key]}
        found = dict(session.execute(select(CatalogueItem.id, CatalogueItem.quantity_unit).where(
            CatalogueItem.group_id == group_id, CatalogueItem.id.in_(ids))).all())
        if set(found) != ids:
            raise InventoryNotFound("Inventory not found")
        for key in ("inputs", "outputs"):
            for line in normalized[key]:
                require_basis(found[UUID(line["itemId"])], normalized_production_quantity(line["quantity"]).unit)
        session.add(RecipeRevision(group_id=group_id, recipe_id=recipe.id,
                                   version=recipe.version, name=normalized["name"]))
        session.flush()
        for direction in ("input", "output"):
            for line in normalized[direction + "s"]:
                quantity = normalized_production_quantity(line["quantity"])
                session.add(RecipeComponent(group_id=group_id, recipe_id=recipe.id,
                    recipe_version=recipe.version, direction=direction,
                    item_id=UUID(line["itemId"]), quantity=storage_amount(quantity),
                    quantity_unit=quantity.unit))
        session.flush()
        return recipe_record(session, group_id, recipe.id, recipe.version)

    def create(self, payload, *, account_id, group_id, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, ADD_PERMISSION)
        normalized = normalize_recipe(payload, canonical_quantities=self._canonical_quantities)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        with self._transaction(group_id) as session:
            def apply():
                recipe = ProductionRecipe(group_id=group_id, id=uuid7())
                session.add(recipe)
                session.flush()
                result = self._append(session, group_id, recipe, normalized)
                append_activity(session, account_id=account_id, kind="created",
                    subject_type="productionRecipe", subject_id=recipe.id,
                    details={"version": recipe.version})
                return result
            result = create_once(session, account_id=account_id, operation="createProductionRecipe",
                                 key=key, payload=normalized, create=apply)
            return canonical_recipe_response(result) if self._canonical_quantities else result

    def revise(self, recipe_id, payload, *, account_id, group_id, expected_version=None, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, UPDATE_PERMISSION)
        _require_uuidv7(recipe_id, "recipe ID")
        require_expected_version(expected_version)
        normalized = normalize_recipe(payload, canonical_quantities=self._canonical_quantities)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        fingerprint = {"recipeId": str(recipe_id), "expectedVersion": expected_version, **normalized}
        try:
            with self._transaction(group_id) as session:
                def apply():
                    recipe = session.scalar(select(ProductionRecipe).where(
                        ProductionRecipe.group_id == group_id, ProductionRecipe.id == recipe_id
                    ).with_for_update())
                    if recipe is None:
                        raise InventoryNotFound("Inventory not found")
                    if recipe.version != expected_version:
                        raise InventoryVersionMismatch("Recipe version changed")
                    if recipe.version == MAX_VERSION:
                        raise OverflowError("Recipe version exhausted")
                    recipe.version += 1
                    session.flush()
                    result = self._append(session, group_id, recipe, normalized)
                    append_activity(session, account_id=account_id, kind="metadata_changed",
                        subject_type="productionRecipe", subject_id=recipe.id,
                        details={"version": recipe.version})
                    return result
                result = create_once(session, account_id=account_id, operation="reviseProductionRecipe",
                                     key=key, payload=fingerprint, create=apply)
                return canonical_recipe_response(result) if self._canonical_quantities else result
        except StaleDataError:
            raise InventoryVersionMismatch("Recipe version changed") from None



class CostRecipeService(ProductionRecipeService):
    """Unmounted recipe-only candidate; no stock or cost mutations.

    Keep recipe revision and receipt semantics identical to the canonical
    service. No generic opt-in on the existing service or transaction.
    """

    def __init__(self, engine, *, check_access, check_permission):
        super().__init__(engine, check_access=check_access,
                         check_permission=check_permission, canonical_quantities=True)

    def _transaction(self, group_id):
        return _cost_candidate_session(self._engine, authorized_group_id=group_id)
