"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    comments,
    documents,
    indexing,
    pages,
    rovo,
    search,
    spaces,
    users,
    workspaces,
)

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(workspaces.router)
api_v1_router.include_router(spaces.router)
api_v1_router.include_router(pages.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(comments.router)
api_v1_router.include_router(search.router)
api_v1_router.include_router(indexing.router)
api_v1_router.include_router(rovo.router)
api_v1_router.include_router(admin.router)
