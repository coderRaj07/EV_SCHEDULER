from models.route import (
    Route,
    Segment,
)


# Default route (used as fallback when scenario JSON has no route_segments).
# New route topologies are defined inline in scenario JSON files via
# route_segments — no registration needed.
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


def get_route_for_direction(base_route, direction):
    """Return the appropriate route for a given direction."""
    from models.route import Direction
    if direction == Direction.REVERSE.value:
        return base_route.reversed()
    return base_route