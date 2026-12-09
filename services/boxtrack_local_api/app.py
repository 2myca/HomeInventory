"""Compose authenticated inventory reads and mutations without importing GroundCore."""
from services.boxtrack_application.inventory_reads import InventoryReadService
from services.boxtrack_application.shared_media import SharedMediaService
from services.boxtrack_application.recent_views import RecentViewService
from services.boxtrack_application.workspace_preferences import WorkspacePreferenceService
from services.boxtrack_application.packing_continuation import PackingContinuationService
from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_updates import InventoryUpdateService
from services.boxtrack_application.stock_transfers import StockTransferService
from services.boxtrack_application.production_recipes import ProductionRecipeService
from services.boxtrack_application.production_events import ProductionEventService
from services.boxtrack_http.local_creates import create_local_creation_routes
from services.boxtrack_http.local_protocol import LocalReadProtocol
from services.boxtrack_http.read_routes import create_read_routes
from services.boxtrack_local_auth.database import require_local_auth_engine
from services.boxtrack_local_auth.http import create_local_auth_app, read_session_cookie
from services.boxtrack_local_auth.identity import LocalIdentityStore
from services.boxtrack_local_auth.sessions import LocalSessionStore


def create_local_inventory_app(auth_engine, inventory_engine, *, origin: str, environ=None):
    """Explicit isolated test composition; no startup migration or server entry point."""
    require_local_auth_engine(auth_engine, environ=environ)
    if (inventory_engine.url.drivername != "mariadb+pymysql"
            or inventory_engine.url.database != "boxtrack_inventory"):
        raise ValueError("Local inventory requires separate MariaDB inventory database")
    app = create_local_auth_app(auth_engine, origin=origin, environ=environ)
    identity = LocalIdentityStore(auth_engine, environ=environ)
    sessions = LocalSessionStore(auth_engine, environ=environ)
    service = InventoryReadService(inventory_engine, check_access=identity.check_access)

    recent_views = RecentViewService(auth_engine, inventory_engine)

    workspace_preferences = WorkspacePreferenceService(auth_engine, inventory_engine)

    packing_continuation = PackingContinuationService(auth_engine, inventory_engine)

    shared_media = SharedMediaService(inventory_engine, check_access=identity.check_access,
                                      check_permission=identity.check_permission)

    production_recipes = ProductionRecipeService(inventory_engine, check_access=identity.check_access,
                                                 check_permission=identity.check_permission)
    production_events = ProductionEventService(inventory_engine, check_access=identity.check_access,
                                               check_permission=identity.check_permission)

    def authenticate(request):
        return sessions.authenticate(read_session_cookie(request)).principal.account_id

    app.register_blueprint(create_read_routes(
        service, authenticate=authenticate, protocol=LocalReadProtocol(), local_confirmation=True, local_labels=True,
        local_location_contents=True, recent_views=recent_views, local_box_activity=True, workspace_preferences=workspace_preferences, packing_continuation=packing_continuation, local_room_gallery=True, local_item_information=True, shared_media=shared_media, local_warranty_policies=True, production_recipes=production_recipes, production_events=production_events))
    creates = InventoryCreateService(inventory_engine, check_access=identity.check_access,
                                     check_permission=identity.check_permission)
    updates = InventoryUpdateService(inventory_engine, check_access=identity.check_access,
                                     check_permission=identity.check_permission)
    stock = StockTransferService(inventory_engine, check_access=identity.check_access,
                                 check_permission=identity.check_permission)
    app.register_blueprint(create_local_creation_routes(creates, authenticate=authenticate,
                                                       origin=origin, updates=updates, stock=stock, recent_views=recent_views, workspace_preferences=workspace_preferences, packing_continuation=packing_continuation, shared_media=shared_media, production_recipes=production_recipes, production_events=production_events))
    return app
