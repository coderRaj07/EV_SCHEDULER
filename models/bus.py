from dataclasses import dataclass


@dataclass
class Bus:
    id: str
    operator: str
    direction: str
    departure: str

    range_km: int = 240

    speed_kmph: int = 60