from app.api.routers.items import router as items_router
from app.api.routers.collections import router as collections_router
from app.api.routers.auth import router as auth_router
from app.api.routers.stats import router as stats_router

__all__ = ["items_router", "collections_router", "auth_router", "stats_router"]
