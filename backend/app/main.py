"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import public_router, require_admin, sync_admin_account
from app.config import settings
from app.database import SessionLocal
from app.routes import router
from app.worlds import ensure_default_worlds


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """
    @brief Synchronize configured administrator credentials on startup

    @return Application lifespan context
    """

    del application
    if not settings.skip_admin_sync_on_startup:
        with SessionLocal() as session:
            sync_admin_account(session)
            if ensure_default_worlds(session):
                session.commit()
    yield


app = FastAPI(
    title="lhlord card catalog",
    version="0.1.0",
    lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)
app.include_router(public_router)
app.include_router(
    router,
    dependencies=[
        Depends(require_admin)
    ]
)
