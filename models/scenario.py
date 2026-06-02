from dataclasses import dataclass, field
from typing import List

from models.bus import Bus
from models.charger import Charger


@dataclass
class Scenario:
    name: str
    route_id: str = "blr-kochi"
    buses: List[Bus] = field(default_factory=list)
    chargers: List[Charger] = field(default_factory=list)
    weights: dict = field(default_factory=lambda: {
        "individual": 1,
        "operator": 1,
        "overall": 1,
    })
