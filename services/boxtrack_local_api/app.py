"""Compose authenticated inventory reads and mutations without importing GroundCore."""
import os

from services.boxtrack_application.barcode_lookup import BarcodeLookupService, OnlineLookup, household_limit
from services.boxtrack_application.barcode_providers import default_providers
from services.boxtrack_application.inventory_reads import InventoryReadService
from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
from services.boxtrack_application.shared_media import SharedMediaService
from services.boxtrack_application.recent_views import RecentViewService
from services.boxtrack_application.workspace_preferences import WorkspacePreferenceService
from services.boxtrack_application.household_settings import HouseholdSettingsService
from services.boxtrack_application.settings import SettingsService
from services.boxtrack_application.packing_continuation import PackingContinuationService
from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_updates import InventoryUpdateService
from services.boxtrack_application.stock_transfers import StockTransferService
from services.boxtrack_application.packing_sessions import PackingSessionService
from services.boxtrack_application.detail_writes import DetailWriteService
from services.boxtrack_application.production_recipes import ProductionRecipeService
from services.boxtrack_application.production_events import ProductionEventService
from services.boxtrack_http.local_creates import create_local_creation_routes
from services.boxtrack_http.local_protocol import LocalReadProtocol
from services.boxtrack_http.read_routes import create_read_routes
from services.boxtrack_local_auth.database import require_local_auth_engine
from services.boxtrack_local_auth.http import create_local_auth_app, read_session_cookie
from services.boxtrack_local_auth.identity import LocalIdentityStore
from services.boxtrack_local_auth.sessions import LocalSessionStore


def create_local_inventory_app(auth_engine, inventory_engine, *, origin: str, environ=None,
                               enable_candidate_v2=False, barcode_providers=None):
    """Isolated local composition; explicit code-only opt-in for candidate v2.

    `barcode_providers` replaces the online providers of the barcode lookup (#237),
    for tests. Without it the real ones are used, at the first lookup that needs them.

    Defaults remain v1 only. No environment flag, request header or user
    preference activates v2, and this factory never writes mode markers.
    """
    if type(enable_candidate_v2) is not bool:
        raise TypeError("Explicit candidate API opt-in required")
    require_local_auth_engine(auth_engine, environ=environ)
    if (inventory_engine.url.drivername != "mariadb+pymysql"
            or inventory_engine.url.database != "boxtrack_inventory"):
        raise ValueError("Local inventory requires separate MariaDB inventory database")
    app = create_local_auth_app(auth_engine, origin=origin, environ=environ)
    identity = LocalIdentityStore(auth_engine, environ=environ)
    sessions = LocalSessionStore(auth_engine, environ=environ)

    # One for both versions: its limits are the instance's, not the contract's.
    configured = os.environ if environ is None else environ
    online = OnlineLookup(default_providers(configured) if barcode_providers is None else barcode_providers,
                          per_household=household_limit(configured))

    def authenticate(request):
        return sessions.authenticate(read_session_cookie(request)).principal.account_id

    for canonical in ((False, True) if enable_candidate_v2 else (False,)):
        reader = CanonicalStockReadService if canonical else InventoryReadService
        # Only this local contract declares the Type and segment details (#178).
        service = reader(inventory_engine, check_access=identity.check_access, type_details=True)
        permissions = dict(check_access=identity.check_access, check_permission=identity.check_permission,
                           canonical_quantities=canonical)
        personal = dict(canonical_quantities=canonical)
        recent_views = RecentViewService(auth_engine, inventory_engine, **personal)
        workspace_preferences = WorkspacePreferenceService(auth_engine, inventory_engine, **personal)
        packing_continuation = PackingContinuationService(auth_engine, inventory_engine, **personal)
        shared_media = SharedMediaService(inventory_engine, **permissions)
        production_recipes = ProductionRecipeService(inventory_engine, **permissions)
        production_events = ProductionEventService(inventory_engine, **permissions)
        packing_session = PackingSessionService(inventory_engine, display_names=identity.display_names,
                                                **permissions)
        household_settings = HouseholdSettingsService(inventory_engine, **permissions)
        common = dict(household_settings=household_settings, settings=SettingsService(inventory_engine, **permissions), recent_views=recent_views, workspace_preferences=workspace_preferences,
                      packing_continuation=packing_continuation, shared_media=shared_media,
                      production_recipes=production_recipes, production_events=production_events,
                      packing_session=packing_session, canonical_quantities=canonical)
        app.register_blueprint(create_read_routes(
            service, authenticate=authenticate, protocol=LocalReadProtocol(),
            local_confirmation=True, local_labels=True, local_location_contents=True,
            local_box_activity=True, local_room_gallery=True, local_item_information=True,
            local_warranty_policies=True, local_store_names=True, **common,
            barcode_lookup=BarcodeLookupService(inventory_engine, reads=service, settings=household_settings,
                                                online=online)))
        app.register_blueprint(create_local_creation_routes(
            InventoryCreateService(inventory_engine, **permissions), authenticate=authenticate,
            origin=origin, updates=InventoryUpdateService(inventory_engine, **permissions),
            stock=StockTransferService(inventory_engine, **permissions),
            details=DetailWriteService(inventory_engine, **permissions), **common))
    return app
