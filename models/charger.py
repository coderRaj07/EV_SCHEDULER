from dataclasses import dataclass
from typing import Optional


@dataclass
class Charger:
    id: str
    station_id: str
    charge_minutes: int = 25


def resolve_charger(chargers: list[Charger], station_id: str, charger_index: int = 0) -> Optional[Charger]:
    """
    Resolve the charger to use for a given station.
    
    For single-charger stations: returns that charger.
    For multi-charger stations: returns the charger at charger_index.
    
    Args:
        chargers: List of all Charger objects.
        station_id: The station to find a charger for.
        charger_index: Index into the list of chargers at this station (default 0).
    
    Returns:
        The Charger, or None if no charger exists at this station.
    """
    station_chargers = [c for c in chargers if c.station_id == station_id]
    if not station_chargers:
        return None
    if charger_index < len(station_chargers):
        return station_chargers[charger_index]
    return station_chargers[-1]  # fallback to last available


def get_chargers_for_station(chargers: list[Charger], station_id: str) -> list[Charger]:
    """Return all chargers at a given station."""
    return [c for c in chargers if c.station_id == station_id]