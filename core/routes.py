from models.route import (
    Route,
    Segment,
)


BLR_KOCHI = Route(
    id="blr-kochi",
    segments=[
        Segment("BENGALURU", "A", 100),
        Segment("A", "B", 120),
        Segment("B", "C", 100),
        Segment("C", "D", 120),
        Segment("D", "KOCHI", 100),
    ]
)

# Extended route with Station E (for curveball scenario)
BLR_KOCHI_WITH_E = Route(
    id="blr-kochi-e",
    segments=[
        Segment("BENGALURU", "A", 100),
        Segment("A", "B", 120),
        Segment("B", "C", 80),    # Changed from 100 → 80
        Segment("C", "D", 120),
        Segment("D", "E", 50),    # New station E
        Segment("E", "KOCHI", 50),# Adjusted final segment
    ]
)


def get_route_for_direction(base_route, direction):
    """Return the appropriate route for a given direction."""
    from models.route import Direction
    if direction == Direction.REVERSE.value:
        return base_route.reversed()
    return base_route


ROUTE_REGISTRY = {
    "blr-kochi": BLR_KOCHI,
    "blr-kochi-e": BLR_KOCHI_WITH_E,
}


def get_route_by_id(route_id: str) -> Route | None:
    """Resolve a route by its ID. Returns None if not found."""
    return ROUTE_REGISTRY.get(route_id)