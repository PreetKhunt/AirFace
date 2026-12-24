"""Route-weight provenance policy for national index aggregation."""

from decimal import Decimal
from typing import Iterable

from app.models.route import Route

OFFICIAL_DGCA_WEIGHT_SOURCE: str | None = None
OFFICIAL_DGCA_ROUTE_WEIGHTS: dict[str, Decimal] | None = None


def official_route_weights_available(routes: Iterable[Route] | None = None) -> bool:
    """Require a source and exact agreement with its approved active route weights."""
    if (
        not OFFICIAL_DGCA_WEIGHT_SOURCE
        or not OFFICIAL_DGCA_WEIGHT_SOURCE.strip()
        or not OFFICIAL_DGCA_ROUTE_WEIGHTS
        or routes is None
    ):
        return False

    active_routes = {route.route_id: Decimal(str(route.dgca_volume_weight)) for route in routes}
    approved_weights = OFFICIAL_DGCA_ROUTE_WEIGHTS
    return active_routes == approved_weights and all(
        weight > 0 for weight in approved_weights.values()
    )


def route_weight_status(
    routes: Iterable[Route] | None = None,
) -> dict[str, str | bool | None]:
    available = official_route_weights_available(routes)
    if available:
        reason = None
    elif (
        not OFFICIAL_DGCA_WEIGHT_SOURCE
        or not OFFICIAL_DGCA_WEIGHT_SOURCE.strip()
        or not OFFICIAL_DGCA_ROUTE_WEIGHTS
    ):
        reason = (
            "No auditable official DGCA route-weight source and approved weight map "
            "are configured."
        )
    elif routes is None:
        reason = "Active route rows are required to verify the approved weight map."
    elif any(weight <= 0 for weight in OFFICIAL_DGCA_ROUTE_WEIGHTS.values()):
        reason = "The approved route-weight map must contain only positive weights."
    else:
        reason = (
            "Stored active route weights do not match the approved source map and "
            "are not approved for national aggregation."
        )
    return {
        "status": "AVAILABLE" if available else "UNAVAILABLE",
        "official_weights_available": available,
        "weight_source": OFFICIAL_DGCA_WEIGHT_SOURCE if available else None,
        "reason": reason,
    }
