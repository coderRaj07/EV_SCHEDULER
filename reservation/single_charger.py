from typing import Any, Optional

from models.charger import resolve_charger
from models.reservation import Reservation
from reservation.base import ReservationStrategy


class SingleChargerStrategy(ReservationStrategy):
    """
    Reservation strategy for single-charger-per-station configurations.
    
    Each station has exactly one charger. Storage is charger_id-keyed
    (unified with MultiChargerStrategy).
    
    The strategy:
    1. Receives station_id from Scheduler
    2. Resolves the single charger at that station
    3. Determines charge duration from that charger's config
    4. Allocates FIFO slot
    5. Returns reservation via Reservation.create()
    
    Queue entries: (start, end, bus_id, operator, charger_id, station_id)
    """

    def __init__(self, chargers: Optional[list] = None):
        self.chargers = chargers or []
        self.schedule: dict[str, list[tuple[int, int, str, str, str, str]]] = {}
        self.history: list[dict] = []

    def _get_default_charger(self, station_id: str) -> str:
        """Get the single charger ID for a station."""
        ch = resolve_charger(self.chargers, station_id)
        if ch:
            return ch.id
        return f"{station_id}-1"

    def _get_charge_minutes_for(self, charger_id: str, default: int = 25) -> int:
        """Get the charge duration for a specific charger."""
        for c in self.chargers:
            if c.id == charger_id:
                return c.charge_minutes
        return default

    def _ensure_queue(self, charger_id: str):
        """Ensure a charger queue exists."""
        if charger_id not in self.schedule:
            self.schedule[charger_id] = []

    def reserve(self, station_id: str, arrival_time: int,
                bus_id: str, operator: str) -> dict:
        """
        Reserve a charging slot at a station's single charger.
        
        Strategy resolves charger and duration from its own config.
        Scheduler provides only: station_id, arrival_time, bus_id, operator.
        """
        # 1. Select the single charger at this station
        resolved_charger_id = self._get_default_charger(station_id)

        # 2. Determine charge duration from charger config
        charge_minutes = self._get_charge_minutes_for(resolved_charger_id)

        # 3. Allocate FIFO slot
        self._ensure_queue(resolved_charger_id)
        queue = self.schedule[resolved_charger_id]
        start = arrival_time
        for s, e, bid, op, chg_id, stn_id in queue:
            if start < e:
                start = e
        end = start + charge_minutes

        # 4. Create reservation (station_id derived from charger_id by factory)
        reservation = Reservation.create(
            bus_id=bus_id,
            charger_id=resolved_charger_id,
            arrival_time=arrival_time,
            start_time=start,
            end_time=end,
            wait_minutes=start - arrival_time,
        )
        resolved_station = reservation.station_id

        # 5. Store
        queue.append((start, end, bus_id, operator, resolved_charger_id, resolved_station))

        self.history.append({
            "station": resolved_station,
            "charger_id": resolved_charger_id,
            "bus_id": bus_id,
            "operator": operator,
            "start": start,
            "end": end,
            "arrival": arrival_time,
            "wait": start - arrival_time,
        })

        return {
            "start": start,
            "end": end,
            "wait": start - arrival_time,
            "charger_id": resolved_charger_id,
            "charge_minutes": charge_minutes,
            "station_id": resolved_station,
        }

    def get_operator_density(self, station_id: str, time_minutes: int,
                             charger_id: Optional[str] = None) -> dict:
        """Return dict of operator -> count at station within 30 min window."""
        window = 30
        operators = {}
        for chg_id, queue in self.schedule.items():
            if charger_id is not None and chg_id != charger_id:
                continue
            chg_station = Reservation.derive_station_id(chg_id)
            if chg_station != station_id:
                continue
            for s, e, bid, op, chg, stn in queue:
                if abs(s - time_minutes) <= window or abs(e - time_minutes) <= window:
                    operators[op] = operators.get(op, 0) + 1
        return operators

    def get_charger_utilization(self, station_id: str) -> float:
        """
        Get station utilization.
        
        Formula: total_occupied_minutes / time_span_minutes
        """
        all_reservations = []
        for chg_id, queue in self.schedule.items():
            chg_station = Reservation.derive_station_id(chg_id)
            if chg_station == station_id:
                all_reservations.extend(queue)

        if not all_reservations:
            return 0.0

        min_start = min(r[0] for r in all_reservations)
        max_end = max(r[1] for r in all_reservations)
        span = max_end - min_start

        if span <= 0:
            return 0.0

        total_busy = sum(r[1] - r[0] for r in all_reservations)
        return min(1.0, total_busy / span)

    def get_station_order(self, station_id: str) -> list[dict]:
        """Return reservations at a station in chronological order."""
        all_reservations = []
        for chg_id, queue in self.schedule.items():
            chg_station = Reservation.derive_station_id(chg_id)
            if chg_station == station_id:
                all_reservations.extend(
                    (s, e, bid, op, chg, stn) for s, e, bid, op, chg, stn in queue
                )

        sorted_res = sorted(all_reservations, key=lambda r: r[0])
        return [
            {
                "order": i + 1,
                "bus_id": r[2],
                "operator": r[3],
                "charger_id": r[4],
                "start_minutes": r[0],
                "end_minutes": r[1],
            }
            for i, r in enumerate(sorted_res)
        ]

    def reset(self):
        """Reset all reservations."""
        self.schedule = {}
        self.history = []

    def snapshot(self) -> dict:
        """Return a deep-copy snapshot of the current schedule."""
        return {chg_id: list(queue) for chg_id, queue in self.schedule.items()}

    def restore(self, snapshot: dict) -> None:
        """Restore schedule from a snapshot."""
        self.schedule = {chg_id: list(queue) for chg_id, queue in snapshot.items()}