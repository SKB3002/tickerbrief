"""Central API router — registers all sub-routers.

Add new feature routers here by importing them and calling
api_router.include_router(). The api_router is then mounted in
app/main.py under settings.api_prefix.
"""

from fastapi import APIRouter

from app.api.v1.health_router import router as health_router
from app.api.v1.memo_router import memo_router
from app.api.v1.retrieval_router import retrieval_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(retrieval_router)
api_router.include_router(memo_router)
