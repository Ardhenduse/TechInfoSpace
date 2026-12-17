"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.telemetry import configure_telemetry
from app.middleware.correlation import CorrelationIdMiddleware
from app.middleware.metrics import PrometheusMetricsMiddleware, metrics_router
from app.middleware.rate_limit import RateLimitMiddleware


def create_app() -> FastAPI:
    """Create and configure the TechInfoSpace FastAPI application."""
    settings = get_settings()
    configure_logging(debug=settings.app_debug)
    configure_telemetry(service_name="techinfospace-backend")

    application = FastAPI(
        title=f"{settings.app_name} API",
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    application.add_middleware(PrometheusMetricsMiddleware)
    application.add_middleware(
        RateLimitMiddleware,
        default_rpm=settings.rate_limit_rpm,
        rovo_rpm=settings.rovo_rate_limit_rpm,
    )
    application.add_middleware(CorrelationIdMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID"],
    )

    register_exception_handlers(application)
    application.include_router(metrics_router)
    application.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
