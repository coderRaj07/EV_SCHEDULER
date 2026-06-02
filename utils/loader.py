import json
import os

from models.bus import Bus
from models.charger import Charger
from models.route import Route, Segment
from models.scenario import Scenario


def load_scenario(path):
    with open(path) as f:
        data = json.load(f)

    buses = [Bus(**b) for b in data.get("buses", [])]
    chargers = [Charger(**c) for c in data.get("chargers", [])]
    weights = data.get("weights", {"individual": 1, "operator": 1, "overall": 1})
    route_id = data.get("route_id", "blr-kochi")

    # Data-driven route: deserialize route_segments from JSON directly.
    # This eliminates the need to register every route in core/routes.py.
    # Falls back to registry-based resolution if no segments provided.
    route = None
    route_segments = data.get("route_segments")
    if route_segments:
        segments = [
            Segment(s["start"], s["end"], s["distance_km"])
            for s in route_segments
        ]
        route = Route(id=route_id, segments=segments)

    name = os.path.splitext(os.path.basename(path))[0]

    return Scenario(name=name, route_id=route_id, route=route, buses=buses,
                    chargers=chargers, weights=weights)


def load_all_scenarios(data_dir=None):
    if data_dir is None:
        # Use script-relative path
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_dir = os.path.join(base_dir, "data")

    scenarios = []
    for fname in sorted(os.listdir(data_dir)):
        if fname.endswith(".json"):
            scenarios.append(load_scenario(os.path.join(data_dir, fname)))
    return scenarios