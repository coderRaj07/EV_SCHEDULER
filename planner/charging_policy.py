from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class BusState:
    """
    Represents the energy state of a bus at a point in time.
    
    This abstracts the bus's condition so ChargingPolicy can make
    decisions without knowing about the Bus dataclass or its internal
    fields directly.
    
    Fields:
        remaining_range_km: How far the bus can travel without charging.
        distance_since_charge: Distance traveled since last charging stop.
        bus_range_km: Maximum range on a full charge (constant for the bus type).
    """
    remaining_range_km: float
    distance_since_charge: float
    bus_range_km: float


@dataclass
class ChargingProfile:
    """
    Represents the charging capability at a station (not a specific charger).
    
    The Planner operates at the station level, not the charger level.
    A ChargingProfile describes what kind of charging is available at a station.
    
    For FullRechargePolicy, any station provides a "full recharge" profile:
    - energy_restored_fraction = 1.0 (full battery)
    
    For PartialRechargePolicy, the profile would be computed from:
    - distance_to_next_stop
    - Station's charger configuration (aggregated)
    
    Design Decision: ChargingProfile is station-level, not charger-level.
    This decouples the Planner from needing to know which specific charger
    a bus will use. The ReservationStrategy handles that later.
    """
    energy_restored_fraction: float = 1.0
    """Fraction of battery restored by charging at this station. 1.0 = full."""
    
    can_charge: bool = True
    """Whether this station has charging capability."""

    @staticmethod
    def full_recharge() -> "ChargingProfile":
        """A station that provides a full recharge."""
        return ChargingProfile(energy_restored_fraction=1.0, can_charge=True)

    @staticmethod
    def no_charging() -> "ChargingProfile":
        """A station that cannot charge (no capable chargers)."""
        return ChargingProfile(energy_restored_fraction=0.0, can_charge=False)

    @staticmethod
    def partial(energy_fraction: float) -> "ChargingProfile":
        """A station that provides a partial recharge."""
        return ChargingProfile(
            energy_restored_fraction=max(0.0, min(1.0, energy_fraction)),
            can_charge=energy_fraction > 0,
        )


class ChargingPolicy(ABC):
    """
    Abstract base class for charging policies.
    
    A ChargingPolicy models the energy behavior of buses and stations.
    It operates on:
    - BusState (abstract bus energy state)
    - ChargingProfile (abstract station charging capability)
    
    The Planner uses ChargingPolicy to validate plans at the station level.
    The ReservationStrategy handles concrete charger selection.
    
    This means:
    - Planner never knows about specific chargers
    - Planner validates via can_reach(BusState, distance, ChargingProfile)
    - ReservationStrategy selects the actual charger later
    """

    @abstractmethod
    def can_reach(self, bus_state: BusState, distance_km: float,
                  charging_profile: ChargingProfile = None) -> bool:
        """
        Determine whether the bus can reach a destination given its current state
        and the charging available at the current station.
        
        Args:
            bus_state: Current energy state of the bus.
            distance_km: Distance to the next target.
            charging_profile: Charging available at the current station.
                              None means no charging stop planned here.
                              
        Returns:
            bool: True if the destination is reachable.
        """
        pass

    @abstractmethod
    def apply_charge(self, bus_state: BusState,
                     charging_profile: ChargingProfile) -> BusState:
        """
        Return a new BusState after applying a charging profile.
        
        This models what happens to the bus's energy state after charging
        at a station with the given profile.
        
        Args:
            bus_state: State before charging.
            charging_profile: What charging is available.
            
        Returns:
            BusState: State after charging.
        """
        pass

    @abstractmethod
    def travel(self, bus_state: BusState, distance_km: float) -> BusState:
        """
        Return a new BusState after traveling a distance.
        
        Args:
            bus_state: State before traveling.
            distance_km: Distance traveled.
            
        Returns:
            BusState: State after traveling (reduced remaining range).
        """
        pass


class FullRechargePolicy(ChargingPolicy):
    """
    Default policy: every charging stop means a full recharge.
    
    After a full recharge, the bus has full range regardless of
    how far it traveled before charging.
    
    Planner calls:
      can_reach(BusState(remaining_range=x), distance)
        → True if x >= distance
    
    At a station with profile = full_recharge:
      apply_charge(BusState(remaining_range=x), full_recharge)
        → BusState(remaining_range=bus_range, distance_since_charge=0)
    """

    def can_reach(self, bus_state: BusState, distance_km: float,
                  charging_profile: ChargingProfile = None) -> bool:
        """
        Can the bus reach the destination?
        
        With FullRechargePolicy, if we charge at this station, we have
        full range. If no charge, we have remaining_range_km.
        """
        if charging_profile and charging_profile.can_charge:
            return distance_km <= bus_state.bus_range_km
        else:
            return distance_km <= bus_state.remaining_range_km

    def apply_charge(self, bus_state: BusState,
                     charging_profile: ChargingProfile) -> BusState:
        """
        After charging with FullRechargePolicy, the bus has full range.
        """
        if not charging_profile.can_charge:
            return bus_state
        
        return BusState(
            remaining_range_km=float(bus_state.bus_range_km),
            distance_since_charge=0.0,
            bus_range_km=bus_state.bus_range_km,
        )

    def travel(self, bus_state: BusState, distance_km: float) -> BusState:
        """
        After traveling, remaining range decreases.
        """
        return BusState(
            remaining_range_km=max(0.0, bus_state.remaining_range_km - distance_km),
            distance_since_charge=bus_state.distance_since_charge + distance_km,
            bus_range_km=bus_state.bus_range_km,
        )


class PartialRechargePolicy(ChargingPolicy):
    """
    Policy for partial charging (future use).
    
    Currently a placeholder to validate the architecture.
    With partial charging:
    - can_reach depends on fraction of charge received
    - apply_charge restores only partial range
    - travel accounts for battery state
    """

    def __init__(self, safety_margin_km: int = 20):
        self.safety_margin_km = safety_margin_km

    def can_reach(self, bus_state: BusState, distance_km: float,
                  charging_profile: ChargingProfile = None) -> bool:
        """
        Can the bus reach the destination considering partial charge?
        """
        if charging_profile and charging_profile.can_charge:
            effective_range = bus_state.bus_range_km * charging_profile.energy_restored_fraction
            return distance_km <= effective_range - self.safety_margin_km
        else:
            return distance_km <= bus_state.remaining_range_km - self.safety_margin_km

    def apply_charge(self, bus_state: BusState,
                     charging_profile: ChargingProfile) -> BusState:
        """
        Apply partial charge: restore fraction of bus range minus safety margin.
        """
        if not charging_profile.can_charge:
            return bus_state
        
        restored_range = bus_state.bus_range_km * charging_profile.energy_restored_fraction
        return BusState(
            remaining_range_km=restored_range,
            distance_since_charge=0.0,
            bus_range_km=bus_state.bus_range_km,
        )

    def travel(self, bus_state: BusState, distance_km: float) -> BusState:
        """
        After traveling, remaining range decreases with safety margin.
        """
        return BusState(
            remaining_range_km=max(0.0, bus_state.remaining_range_km - distance_km - self.safety_margin_km),
            distance_since_charge=bus_state.distance_since_charge + distance_km,
            bus_range_km=bus_state.bus_range_km,
        )


def station_profile(charging_policy: ChargingPolicy, bus_state: BusState,
                    distance_to_next: float = 0) -> ChargingProfile:
    """
    Resolve a station-level ChargingProfile for planning purposes.
    
    This is the bridge between Planner (station level) and
    ReservationStrategy (charger level).
    
    The Planner calls this to get an abstract profile for a station.
    The ReservationStrategy later resolves the actual charger.
    
    For FullRechargePolicy: always returns full_recharge profile.
    For PartialRechargePolicy: returns profile based on distance_to_next.
    """
    if isinstance(charging_policy, FullRechargePolicy):
        return ChargingProfile.full_recharge()
    elif isinstance(charging_policy, PartialRechargePolicy):
        if distance_to_next <= 0:
            return ChargingProfile.no_charging()
        fraction = min(1.0, distance_to_next / 240.0)
        return ChargingProfile.partial(fraction)
    return ChargingProfile.full_recharge()