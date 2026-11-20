from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chicago_crime_backend.core.config import get_settings
from chicago_crime_backend.routers import analytics, health, stats, studio, trend
from chicago_crime_backend.routers import map as map_router
from chicago_crime_backend.services import boundary_service

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    boundary_service.load_boundaries()
    yield


app = FastAPI(title="Chicago Crime Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(analytics.router)
app.include_router(health.router)
app.include_router(stats.router)
app.include_router(map_router.router)
app.include_router(studio.router)
app.include_router(trend.router)
