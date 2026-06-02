from collections import defaultdict
from typing import Any, Optional

from models.reservation import Reservation
from reservation.base import ReservationStrategy


class MultiChargerStrategy(ReservationStrategy):
    """
    Reservation strategy supporting multiple chargers per station.
    
    Each charger has its own independent FIFO queue.
    Storage is charger_id-keyed (unified with SingleChargerStrategy).
    
    Charger selection: earliest-available.
    Charge duration: from the selected charger's configuration.
    
    Queue entries: (start, end, bus_id, operator, charger_id, station_id)
    """

    def __init__(self, chargers: list):
        self.chargers = list(chargers)

        self._station_chargers: dict[str, list[str]] = defaultdict(list)
        self._charger_charge_minutes: dict[str, int] = {}

        for c in chargers:
            self._station_chargers[c.station_id].append(c.id)
            self._charger_charge_minutes[c.id] = c.charge_minutes

        self.schedule: dict[str, list[tuple[int, int, str, str, str, str]]] = {}
        self.history: list[dict] = []

    def _get_chargers(self, station_id: str) -> list[str]:
        """Get charger IDs for a station."""
        chargers = self._station_chargers.get(station_id, [])
        if not chargers:
            fallback_id = f"{station_id}-1"
            chargers = [fallback_id]
        return chargers

    def _ensure_queue(self, charger_id: str):
        """Ensure a charger queue exists."""
        if charger_id not in self.schedule:
            self.schedule[charger_id] = []

    def _get_charge_minutes(self, charger_id: str, default: int = 25) -> int:
        """Get the charge duration for a specific charger."""
        return self._charger_charge_minutes.get(charger_id, default)

    def _get_earliest_charger(self, station_id: str, arrival_time: int) -> tuple[str, int]:
        """Find the charger available earliest at this station."""
        chargers = self._get_chargers(station_id)
        best_charger = chargers[0]
        best_start = float('inf')

        for charger_id in chargers:
            self._ensure_queue(charger_id)
            queue = self.schedule[charger_id]
            start = arrival_time
            for s, e, bid, op, chg_id, stn_id in queue:
                if start < e:
                    start = e
            if start < best_start:
                best_start = start
                best_charger = charger_id

        return best_charger, int(best_start)

    def reserve(self, station_id: str, arrival_time: int,
                bus_id: str, operator: str) -> dict:
        """
        Reserve a charging slot.
        
        Strategy determines charger (earliest-available) and charge duration
        from the selected charger's configuration.
        """
        # 1. Select charger (earliest-available)
        resolved_charger_id, start = self._get_earliest_charger(
            station_id, arrival_time
        )

        # 2. Determine charge duration from charger config
        charge_minutes = self._get_charge_minutes(resolved_charger_id)

        # 3. Allocate slot
        self._ensure_queue(resolved_charger_id)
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
        self.schedule[resolved_charger_id].append(
            (start, end, bus_id, operator, resolved_charger_id, resolved_station)
        )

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
        """Get average station utilization across all chargers."""
        chargers = self._get_chargers(station_id)
        if not chargers:
            return 0.0

        total_util = 0.0
        for chg_id in chargers:
            self._ensure_queue(chg_id)
            queue = self.schedule.get(chg_id, [])
            if not queue:
                continue
            min_start = min(r[0] for r in queue)
            max_end = max(r[1] for r in queue)
            span = max_end - min_start
            if span > 0:
                total_busy = sum(r[1] - r[0] for r in queue)
                total_util += min(1.0, total_busy / span)

        return total_util / len(chargers) if chargers else 0.0

    def get_station_order(self, station_id: str) -> list[dict]:
        """Return all reservations at a station, sorted chronologically."""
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