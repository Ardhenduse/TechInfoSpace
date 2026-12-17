"""OpenTelemetry tracing setup for TechInfoSpace."""

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider


def configure_telemetry(service_name: str = "techinfospace-backend") -> trace.Tracer:
    """Initialize OpenTelemetry TracerProvider cleanly for local tracing."""
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)
