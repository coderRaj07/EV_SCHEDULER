from dataclasses import dataclass, field
from typing import List, Optional

from models.bus import Bus
from models.charger import Charger
from models.route import Route


@dataclass
class Scenario:
    name: str
    route_id: str = "blr-kochi"
    route: Optional[Route] = None
    buses: List[Bus] = field(default_factory=list)
    chargers: List[Charger] = field(default_factory=list)
    weights: dict = field(default_factory=lambda: {
        "individual": 1,
        "operator": 1,
        "overall": 1,
    })