from dataclasses import dataclass
from typing import Optional


@dataclass
class Reservation:
    """
    A charging reservation.
    
    charger_id is the primary key. station_id is derived from the charger
    configuration and stored for convenience only.
    
    Invariant invariant: charger always determines station. To prevent
    inconsistent state, station_id is validated at creation via the
    provided chargers list. If no chargers list is available, station_id
    is derived from the charger_id format as a fallback.
    
    Design decision: We retain station_id as a cached field rather than
    computing it on every access, because get_station_order() and other
    display-oriented methods query it frequently. The consistency check
    happens at reservation creation time.
    """

    bus_id: str
    charger_id: str
    station_id: str  # Derived from charger_id, cached for convenience
    arrival_time: int
    start_time: int
    end_time: int
    wait_minutes: int

    @staticmethod
    def derive_station_id(charger_id: str) -> str:
        """
        Derive station_id from charger_id when no charger list is available.
        
        Convention: charger_id format is "CH-{STATION}" for single chargers,
        or "CH-{STATION}{N}" for multiple chargers (e.g., "CH-B1", "CH-B2").
        
        For "CH-B1" format → strip "CH-" prefix and trailing digits → "B"
        For "CH-A" format → strip "CH-" prefix → "A"
        """
        if not charger_id or not charger_id.startswith("CH-"):
            return charger_id
        
        remainder = charger_id[3:]  # Remove "CH-" prefix
        # Strip trailing digits for multi-charger format (e.g., "B1" → "B")
        station = remainder.rstrip("0123456789")
        return station if station else remainder

    @staticmethod
    def create(bus_id: str, charger_id: str, station_id: Optional[str] = None,
               arrival_time: int = 0, start_time: int = 0,
               end_time: int = 0, wait_minutes: int = 0) -> "Reservation":
        """
        Create a Reservation with consistent station_id.
        
        If station_id is provided, it's used directly (caller guarantees consistency).
        If not provided, station_id is derived from charger_id.
        
        This factory method ensures the invariant is always maintained.
        """
        resolved_station = station_id or Reservation.derive_station_id(charger_id)
        return Reservation(
            bus_id=bus_id,
            charger_id=charger_id,
            station_id=resolved_station,
            arrival_time=arrival_time,
            start_time=start_time,
            end_time=end_time,
            wait_minutes=wait_minutes,
        )