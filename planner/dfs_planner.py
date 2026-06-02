from itertools import combinations

from planner.base import PlannerStrategy
from planner.charging_policy import (
    ChargingPolicy, ChargingProfile, BusState, FullRechargePolicy, station_profile
)


class DFSPlanner(PlannerStrategy):
    """
    Depth-First Search planner that enumerates valid station combinations.
    
    Operates at the STATION level, not the charger level.
    Uses ChargingPolicy + ChargingProfile to validate plans.
    Never knows about specific chargers.
    
    Ownership boundaries:
    - Planner: station combinations only
    - ChargingPolicy: energy modeling via BusState + ChargingProfile
    - ReservationStrategy: concrete charger assignment (unknown to Planner)
    
    This means PartialRechargePolicy, SOC-aware charging, etc.
    can be added without modifying this class.
    """

    def __init__(self, charging_policy: ChargingPolicy = None):
        """
        Args:
            charging_policy: Policy for energy/range validation.
                             Defaults to FullRechargePolicy.
        """
        self.charging_policy = charging_policy or FullRechargePolicy()

    def generate_plans(self, route, bus):
        """
        Generate valid charging plans for a bus on a route.
        
        Validates plans at the station level using BusState + ChargingProfile.
        No charger knowledge required.
        """
        station_distances = route.get_station_distances()
        charging_stations = route.get_stations_between()

        plans = []

        for r in range(1, len(charging_stations) + 1):
            for combo in combinations(charging_stations, r):
                sorted_combo = sorted(
                    combo, key=lambda s: station_distances[s]
                )
                if self._is_valid(sorted_combo, station_distances, bus):
                    plans.append(list(sorted_combo))

        return plans

    def _is_valid(self, plan, station_distances, bus):
        """
        Validate a charging plan using ChargingPolicy at station level.
        
        Flow for each plan:
        1. Start with BusState(full_range, 0 distance_since_charge, bus_range)
        2. For each station in plan:
           a. Travel to station → compute remaining range
           b. Check if reachable: policy.can_reach(bus_state, leg_distance)
           c. If unreachable → plan invalid
           d. Create station-level ChargingProfile
           e. Apply charge → update bus_state
        3. Check final leg to destination
        """
        stations_list = list(station_distances.keys())
        final_station = stations_list[-1]

        # Initial state: full battery, no distance traveled
        bus_state = BusState(
            remaining_range_km=float(bus.range_km),
            distance_since_charge=0.0,
            bus_range_km=float(bus.range_km),
        )
        current_position = 0.0

        for station in plan:
            target_dist = float(station_distances[station])
            leg_distance = target_dist - current_position

            # Can we reach this station?
            if not self.charging_policy.can_reach(bus_state, leg_distance):
                return False

            # Travel to station
            bus_state = self.charging_policy.travel(bus_state, leg_distance)

            # Create station-level charging profile
            # (Planner doesn't know about specific chargers)
            profile = self._get_station_profile(bus_state, station, plan,
                                                 station_distances, final_station)

            # Apply charge
            bus_state = self.charging_policy.apply_charge(bus_state, profile)
            current_position = target_dist

        # Final leg to destination
        final_leg = float(station_distances[final_station]) - current_position
        return self.charging_policy.can_reach(bus_state, final_leg)

    def _get_station_profile(self, bus_state: BusState, station: str,
                              plan: list, station_distances: dict,
                              final_station: str) -> ChargingProfile:
        """
        Get a station-level charging profile for planning.
        
        For FullRechargePolicy, always returns full recharge profile.
        For PartialRechargePolicy, computes based on distance to next stop.
        
        The ReservationStrategy will later resolve the actual charger.
        """
        # Determine distance to next stop from this station
        sorted_plan = sorted(plan, key=lambda s: station_distances[s])
        current_idx = sorted_plan.index(station)
        if current_idx + 1 < len(sorted_plan):
            next_station = sorted_plan[current_idx + 1]
            distance_to_next = station_distances[next_station] - station_distances[station]
        else:
            distance_to_next = station_distances[final_station] - station_distances[station]

        return station_profile(self.charging_policy, bus_state, distance_to_next)