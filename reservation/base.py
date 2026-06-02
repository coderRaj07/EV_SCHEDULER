from abc import ABC, abstractmethod
from typing import Any, Optional


class ReservationStrategy(ABC):
    """
    Abstract base class for reservation strategies.
    
    Ownership boundaries:
    - ReservationStrategy owns concrete charger selection
    - ReservationStrategy owns charge duration resolution from charger config
    - Scheduler delegates to strategy (no charger knowledge)
    - Planner never touches this
    
    The strategy:
    1. Receives a station_id from Scheduler
    2. Selects a concrete charger at that station
    3. Determines charge duration from the selected charger's config
    4. Allocates the time slot
    5. Returns reservation details
    
    Storage is always charger_id-keyed (unified across strategies).
    """

    @abstractmethod
    def reserve(self, station_id: str, arrival_time: int,
                bus_id: str, operator: str) -> dict:
        """
        Reserve a charging slot at a station.
        
        The strategy selects the specific charger and determines
        the charge duration. Scheduler provides only the station.
        
        Args:
            station_id: The station where charging occurs.
            arrival_time: Minutes since midnight when bus arrives.
            bus_id: Unique bus identifier.
            operator: Bus operator name.
            
        Returns:
            dict: {
                "charger_id": str,      # which charger was assigned
                "charge_minutes": int,  # actual charge duration used
                "start": int,           # start time in minutes
                "end": int,             # end time in minutes
                "wait": int,            # wait time in minutes
                "station_id": str,      # station where charging occurs
            }
        """
        pass

    @abstractmethod
    def get_operator_density(self, station_id: str, time_minutes: int,
                             charger_id: Optional[str] = None) -> dict:
        """
        Return dict of operator -> count of buses at given station/charger around given time.
        
        Args:
            station_id: The station to check.
            time_minutes: Time window center.
            charger_id: Optional specific charger to filter by.
            
        Returns:
            dict: {operator_name: count, ...}
        """
        pass

    @abstractmethod
    def get_station_order(self, station_id: str) -> list[dict]:
        """
        Return reservations at a station in chronological order.
        
        Returns:
            list[dict]: [{"order": int, "bus_id": str, "operator": str,
                          "charger_id": str, "start_minutes": int, "end_minutes": int}, ...]
        """
        pass

    @abstractmethod
    def reset(self):
        """Reset all reservations (for starting fresh per-scenario)."""
        pass

    @abstractmethod
    def snapshot(self) -> Any:
        """
        Return a serializable snapshot of the current reservation state
        for rollback support during plan evaluation.
        """
        pass

    @abstractmethod
    def restore(self, snapshot: Any) -> None:
        """Restore reservation state from a previously taken snapshot."""
        pass

    @abstractmethod
    def get_charger_utilization(self, station_id: str) -> float:
        """
        Return utilization metric for a station.
        
        Formula:
            utilization = total_occupied_minutes / time_span_minutes
            where time_span = max_end_time - min_start_time across all reservations at station
            and total_occupied = sum of (end - start) for all reservations at station
            
        Returns 0.0 for empty stations.
        Values range from 0.0 (empty) to 1.0 (fully occupied throughout the span).
        """
        pass