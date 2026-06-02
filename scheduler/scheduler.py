from typing import Optional

from models.charger import Charger
from planner.charging_policy import ChargingPolicy, FullRechargePolicy


class Scheduler:
    """
    Core orchestrator that composes Planner, Scorer, and Reservation strategies.
    
    Ownership boundaries (FINAL):
    - PlannerStrategy       → generates station-level charging plans
    - ChargingPolicy        → energy modeling via BusState + ChargingProfile
    - ReservationStrategy   → concrete charger selection + charge duration
    - Scheduler             → orchestrates only (delegates to strategies)
    - Charger               → configuration data only
    
    The Scheduler does NOT:
    - Know about charger selection (delegated to ReservationStrategy)
    - Know about charge duration (ReservationStrategy determines from charger config)
    - Know about energy/range modeling (delegated to ChargingPolicy)
    - Hardcode any configuration values
    
    Future: schedule_all_buses() enables global optimization via OR-Tools.
    """

    def __init__(
        self,
        planner,
        scorer,
        reservation_strategy,
        chargers: Optional[list[Charger]] = None,
        charging_policy: Optional[ChargingPolicy] = None,
    ):
        self.planner = planner
        self.scorer = scorer
        self.reservation = reservation_strategy
        self.chargers = chargers or []
        self.charging_policy = charging_policy or FullRechargePolicy()

    def schedule_bus(self, route, bus):
        """Schedule a single bus (greedy local optimization)."""
        plans = self.planner.generate_plans(route, bus)

        if not plans:
            return None

        best_plan = None
        best_score = float("inf")
        best_timeline = None

        station_distances = route.get_station_distances()
        speed_kmph = bus.speed_kmph
        minutes_per_km = 60.0 / max(speed_kmph, 1)

        stations_list = list(station_distances.keys())
        final_station = stations_list[-1]

        snapshot = self._snapshot_reservation()

        for plan in plans:
            self._restore_reservation(snapshot)

            timeline = self._simulate_journey(
                bus, station_distances, minutes_per_km, plan, final_station
            )

            if timeline is None:
                continue

            total_wait = sum(
                t["wait_minutes"] for t in timeline if t["event"] == "charge"
            )
            operator_penalty = self._compute_operator_penalty(bus, timeline)
            network_penalty = self._compute_network_penalty(timeline)
            score = self.scorer.score(total_wait, operator_penalty, network_penalty)

            if score < best_score:
                best_score = score
                best_plan = plan
                best_timeline = timeline

        self._restore_reservation(snapshot)
        if best_plan and best_timeline:
            # Re-commit the winning timeline's reservations directly.
            # Avoids a second _simulate_journey() pass over the same plan.
            for entry in best_timeline:
                if entry["event"] == "charge":
                    self.reservation.reserve(
                        station_id=entry["station"],
                        arrival_time=entry["_arrival_minutes"],
                        bus_id=bus.id,
                        operator=bus.operator,
                    )

        return {
            "plan": best_plan,
            "score": best_score if best_score != float("inf") else 0,
            "timeline": best_timeline,
        }

    def schedule_all_buses(self, route, buses):
        """
        Schedule multiple buses.
        
        CURRENT: Sequential greedy (each bus locks decisions).
        FUTURE:  Replace with OR-Tools CP-SAT global optimization.
                 Same interface, different internal implementation.
        """
        results = []
        for bus in buses:
            bus_route = route
            if hasattr(bus, 'direction') and bus.direction == 'REVERSE':
                bus_route = route.reversed()
            result = self.schedule_bus(bus_route, bus)
            results.append(result)
        return results

    def _snapshot_reservation(self):
        return self.reservation.snapshot()

    def _restore_reservation(self, snapshot):
        self.reservation.restore(snapshot)

    def _simulate_journey(self, bus, station_distances, minutes_per_km, plan, final_station):
        """Simulate a bus journey. Scheduler provides only station-level info to reservation."""
        from utils.time_utils import time_to_minutes, minutes_to_time

        departure_minutes = time_to_minutes(bus.departure)
        timeline = []
        current_position = 0
        current_time = departure_minutes
        stations_list = list(station_distances.keys())
        start_station = stations_list[0]

        timeline.append({
            "event": "depart",
            "station": start_station,
            "arrival_time": minutes_to_time(current_time),
            "start_time": minutes_to_time(current_time),
            "end_time": minutes_to_time(current_time),
            "wait_minutes": 0,
            "_arrival_minutes": current_time,
            "_start_minutes": current_time,
            "_end_minutes": current_time,
        })

        sorted_plan = sorted(plan, key=lambda s: station_distances[s])

        for station in sorted_plan:
            target_dist = station_distances[station]
            travel_dist = target_dist - current_position
            travel_time = int(travel_dist * minutes_per_km)
            current_time += travel_time
            arrival_time = current_time

            # Delegate to ReservationStrategy:
            # Scheduler provides only: station_id, arrival_time, bus_id, operator
            # Strategy determines: charger selection, charge duration, slot allocation
            charge_result = self.reservation.reserve(
                station_id=station,
                arrival_time=arrival_time,
                bus_id=bus.id,
                operator=bus.operator,
            )

            timeline.append({
                "event": "charge",
                "station": station,
                "charger_id": charge_result.get("charger_id", ""),
                "arrival_time": minutes_to_time(arrival_time),
                "start_time": minutes_to_time(charge_result["start"]),
                "end_time": minutes_to_time(charge_result["end"]),
                "wait_minutes": charge_result["wait"],
                "_arrival_minutes": arrival_time,
                "_start_minutes": charge_result["start"],
                "_end_minutes": charge_result["end"],
            })

            current_time = charge_result["end"]
            current_position = target_dist

        final_dist = station_distances[final_station]
        travel_dist = final_dist - current_position
        travel_time = int(travel_dist * minutes_per_km)
        current_time += travel_time

        timeline.append({
            "event": "arrive",
            "station": final_station,
            "arrival_time": minutes_to_time(current_time),
            "start_time": minutes_to_time(current_time),
            "end_time": minutes_to_time(current_time),
            "wait_minutes": 0,
            "_arrival_minutes": current_time,
            "_start_minutes": current_time,
            "_end_minutes": current_time,
        })

        return timeline

    def _compute_operator_penalty(self, bus, timeline):
        """
        Compute operator penalty: same-operator overlaps at charging stations.
        Counted once per station. Self excluded. Uses raw minute values.
        """
        penalty = 0
        for entry in timeline:
            if entry["event"] == "charge":
                station = entry["station"]
                charge_start = entry["_start_minutes"]
                other_ops = self.reservation.get_operator_density(
                    station, charge_start, charger_id=None
                )
                same_op_count = other_ops.get(bus.operator, 0)
                if same_op_count > 0:
                    penalty += max(0, same_op_count - 1)
        return max(0, penalty)

    def _compute_network_penalty(self, timeline):
        """
        Compute network penalty based on station congestion.
        
        FORMULA:
            network_penalty = SUM(utilization(s)) for each visited station s
            utilization(s) = total_occupied_minutes / time_span_minutes
        
        - total_occupied_minutes = sum of (end - start) for all reservations at station
        - time_span_minutes = latest_end - earliest_start across all reservations
        
        Range: 0.0 (no congestion) to N.0 (N visited stations, all fully occupied).
        """
        visited_stations = set()
        total_congestion = 0.0
        for entry in timeline:
            if entry["event"] == "charge":
                station = entry["station"]
                if station not in visited_stations:
                    visited_stations.add(station)
                    try:
                        util = self.reservation.get_charger_utilization(station)
                        total_congestion += util
                    except (AttributeError, NotImplementedError):
                        pass
        return total_congestion