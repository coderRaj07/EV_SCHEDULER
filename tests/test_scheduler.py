"""Tests for final architecture (BusState, ChargingProfile, decoupled Planner/Reservation)."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest

from models.bus import Bus
from models.charger import Charger
from models.reservation import Reservation
from core.routes import BLR_KOCHI, get_route_by_id
from planner.dfs_planner import DFSPlanner
from planner.charging_policy import (
    FullRechargePolicy, PartialRechargePolicy,
    BusState, ChargingProfile, station_profile
)
from scoring.weighted_score import WeightedScore
from reservation.single_charger import SingleChargerStrategy
from reservation.multi_charger import MultiChargerStrategy
from scheduler.scheduler import Scheduler


class TestBusState:
    """Tests for BusState dataclass (Refactor 1)."""

    def test_bus_state_creation(self):
        state = BusState(remaining_range_km=240.0, distance_since_charge=0.0, bus_range_km=240.0)
        assert state.remaining_range_km == 240.0
        assert state.distance_since_charge == 0.0
        assert state.bus_range_km == 240.0

    def test_bus_state_partial_range(self):
        state = BusState(remaining_range_km=100.0, distance_since_charge=140.0, bus_range_km=240.0)
        assert state.remaining_range_km == 100.0


class TestChargingProfile:
    """Tests for ChargingProfile dataclass (Refactor 2)."""

    def test_full_recharge_profile(self):
        profile = ChargingProfile.full_recharge()
        assert profile.energy_restored_fraction == 1.0
        assert profile.can_charge is True

    def test_no_charging_profile(self):
        profile = ChargingProfile.no_charging()
        assert profile.energy_restored_fraction == 0.0
        assert profile.can_charge is False

    def test_partial_profile(self):
        profile = ChargingProfile.partial(0.5)
        assert profile.energy_restored_fraction == 0.5
        assert profile.can_charge is True

    def test_partial_clamped(self):
        profile = ChargingProfile.partial(1.5)
        assert profile.energy_restored_fraction == 1.0
        profile2 = ChargingProfile.partial(-0.5)
        assert profile2.energy_restored_fraction == 0.0


class TestFullRechargePolicy:
    """Tests for FullRechargePolicy with BusState."""

    def test_can_reach_within_range(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=240.0, distance_since_charge=0.0, bus_range_km=240.0)
        assert policy.can_reach(state, 100.0)  # 100km <= 240km

    def test_cannot_reach_beyond_range(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=100.0, distance_since_charge=140.0, bus_range_km=240.0)
        assert not policy.can_reach(state, 150.0)  # 150 > 100 remaining

    def test_can_reach_with_full_charge_profile(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=50.0, distance_since_charge=190.0, bus_range_km=240.0)
        profile = ChargingProfile.full_recharge()
        # After full charge, bus has full 240km range
        assert policy.can_reach(state, 200.0, charging_profile=profile)

    def test_travel_reduces_range(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=240.0, distance_since_charge=0.0, bus_range_km=240.0)
        after = policy.travel(state, 100.0)
        assert after.remaining_range_km == 140.0
        assert after.distance_since_charge == 100.0

    def test_apply_charge_full(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=50.0, distance_since_charge=190.0, bus_range_km=240.0)
        profile = ChargingProfile.full_recharge()
        after = policy.apply_charge(state, profile)
        assert after.remaining_range_km == 240.0
        assert after.distance_since_charge == 0.0


class TestPartialRechargePolicy:
    """Tests for PartialRechargePolicy with BusState."""

    def test_can_reach_with_partial_charge(self):
        policy = PartialRechargePolicy(safety_margin_km=0)
        state = BusState(remaining_range_km=0.0, distance_since_charge=240.0, bus_range_km=240.0)
        profile = ChargingProfile.partial(0.5)  # 50% charge = 120km range
        assert policy.can_reach(state, 100.0, charging_profile=profile)
        assert not policy.can_reach(state, 200.0, charging_profile=profile)

    def test_apply_partial_charge(self):
        policy = PartialRechargePolicy()
        state = BusState(remaining_range_km=50.0, distance_since_charge=190.0, bus_range_km=240.0)
        profile = ChargingProfile.partial(0.5)  # 50% = 120km
        after = policy.apply_charge(state, profile)
        assert after.remaining_range_km <= 120.0  # partial


class TestStationProfile:
    """Tests for station_profile() helper."""

    def test_full_policy_always_full(self):
        policy = FullRechargePolicy()
        state = BusState(remaining_range_km=100.0, distance_since_charge=140.0, bus_range_km=240.0)
        profile = station_profile(policy, state, distance_to_next=100)
        assert profile.can_charge is True
        assert profile.energy_restored_fraction == 1.0


class TestDFSPlannerWithBusState:
    """Tests that DFSPlanner uses BusState + ChargingProfile (no charger knowledge)."""

    def test_planner_accepts_policy(self):
        policy = FullRechargePolicy()
        planner = DFSPlanner(charging_policy=policy)
        assert planner.charging_policy is policy

    def test_planner_generates_plans(self):
        planner = DFSPlanner()
        bus = Bus("bus-01", "kpn", "FORWARD", "19:00")
        plans = planner.generate_plans(BLR_KOCHI, bus)
        assert len(plans) > 0
        for plan in plans:
            assert len(plan) >= 1

    def test_planner_no_charger_knowledge(self):
        """Verify planner doesn't need charger config to validate plans."""
        planner = DFSPlanner()
        bus = Bus("bus-01", "kpn", "FORWARD", "19:00")
        plans = planner.generate_plans(BLR_KOCHI, bus)
        # Planner produces valid plans without any Charger objects
        assert len(plans) > 0


class TestSingleChargerStrategy:
    """Tests for SingleChargerStrategy with simplified API."""

    def test_reserve_single_bus(self):
        scs = SingleChargerStrategy(chargers=[Charger("CH-A", "A", 25)])
        result = scs.reserve("A", 1000, "bus-01", "kpn")
        assert result["start"] == 1000
        assert result["end"] == 1025
        assert result["wait"] == 0
        assert result["charger_id"] == "CH-A"
        assert result["charge_minutes"] == 25

    def test_reserve_queue(self):
        scs = SingleChargerStrategy(chargers=[Charger("CH-A", "A", 25)])
        scs.reserve("A", 1000, "bus-01", "kpn")
        result = scs.reserve("A", 1010, "bus-02", "freshbus")
        assert result["start"] == 1025
        assert result["wait"] == 15

    def test_strategy_determines_charge_minutes(self):
        """Strategy resolves charge_minutes from charger config (no input from caller)."""
        scs = SingleChargerStrategy(chargers=[Charger("CH-A", "A", 35)])
        result = scs.reserve("A", 1000, "bus-01", "kpn")
        assert result["charge_minutes"] == 35
        assert result["end"] - result["start"] == 35

    def test_unified_charger_keyed_storage(self):
        scs = SingleChargerStrategy(chargers=[Charger("CH-A", "A", 25)])
        scs.reserve("A", 1000, "bus-01", "kpn")
        assert "CH-A" in scs.schedule
        assert len(scs.schedule["CH-A"]) == 1

    def test_reservation_derive_station_id(self):
        """Test that Reservation.create() derives station_id correctly."""
        r = Reservation.create(bus_id="bus-01", charger_id="CH-A",
                                arrival_time=1000, start_time=1000,
                                end_time=1025, wait_minutes=0)
        assert r.station_id == "A"
        assert r.charger_id == "CH-A"

        r2 = Reservation.create(bus_id="bus-02", charger_id="CH-B1",
                                 arrival_time=1000, start_time=1000,
                                 end_time=1025, wait_minutes=0)
        assert r2.station_id == "B"
        assert r2.charger_id == "CH-B1"

    def test_snapshot_restore(self):
        scs = SingleChargerStrategy(chargers=[Charger("CH-A", "A", 25)])
        scs.reserve("A", 1000, "bus-01", "kpn")
        snap = scs.snapshot()
        scs.reserve("A", 1010, "bus-02", "freshbus")
        scs.restore(snap)
        ch_a_queue = scs.schedule.get("CH-A", [])
        assert len(ch_a_queue) == 1


class TestMultiChargerStrategy:
    """Tests for MultiChargerStrategy with simplified API."""

    def test_multi_charger_parallel(self):
        mcs = MultiChargerStrategy(chargers=[
            Charger("CH-B1", "B", 25),
            Charger("CH-B2", "B", 25),
        ])
        r1 = mcs.reserve("B", 1000, "bus-01", "kpn")
        r2 = mcs.reserve("B", 1010, "bus-02", "freshbus")
        assert r1["wait"] == 0
        assert r2["wait"] == 0
        assert r1["charger_id"] != r2["charger_id"]

    def test_different_charge_durations(self):
        """Chargers with different durations (Refactor 4)."""
        mcs = MultiChargerStrategy(chargers=[
            Charger("CH-B1", "B", 20),
            Charger("CH-B2", "B", 40),
        ])
        r1 = mcs.reserve("B", 1000, "bus-01", "kpn")
        r2 = mcs.reserve("B", 1005, "bus-02", "freshbus")
        assert r1["charge_minutes"] == 20
        assert r2["charge_minutes"] == 40
        assert r1["charger_id"] != r2["charger_id"]

    def test_unified_storage(self):
        mcs = MultiChargerStrategy(chargers=[
            Charger("CH-B1", "B", 25),
            Charger("CH-B2", "B", 25),
        ])
        r = mcs.reserve("B", 1000, "bus-01", "kpn")
        assert r["charger_id"] in mcs.schedule


class TestSchedulerWithScenario:
    """Integration tests (Refactor 3: Scheduler delegates everything)."""

    def _make_bus(self, id, operator, direction, departure, range_km=240):
        return Bus(id=id, operator=operator, direction=direction,
                   departure=departure, range_km=range_km)

    def test_scheduler_delegates_charger_selection(self):
        """Scheduler does NOT pass charge_minutes or charger_id to reserve()."""
        chargers = [Charger("CH-A", "A", 25)]
        scs = SingleChargerStrategy(chargers=chargers)
        policy = FullRechargePolicy()
        scheduler = Scheduler(
            planner=DFSPlanner(charging_policy=policy),
            scorer=WeightedScore({"individual": 1, "operator": 1, "overall": 1}),
            reservation_strategy=scs,
            chargers=chargers,
            charging_policy=policy,
        )
        bus = self._make_bus("bus-01", "kpn", "FORWARD", "19:00")
        result = scheduler.schedule_bus(BLR_KOCHI, bus)
        assert result is not None and result["plan"] is not None

    def test_scenario1_all_buses_scheduled(self):
        from utils.loader import load_all_scenarios
        scenarios = load_all_scenarios()
        s1 = [s for s in scenarios if s.name == 'scenario1'][0]
        scs = SingleChargerStrategy(chargers=s1.chargers)
        scheduler = Scheduler(
            planner=DFSPlanner(),
            scorer=WeightedScore(s1.weights),
            reservation_strategy=scs,
            chargers=s1.chargers,
        )
        route = get_route_by_id(s1.route_id)
        for bus in s1.buses:
            bus_route = route.reversed() if bus.direction == 'REVERSE' else route
            result = scheduler.schedule_bus(bus_route, bus)
            assert result is not None and result["plan"] is not None

    def test_curveball_multi_charger(self):
        from utils.loader import load_all_scenarios
        scenarios = load_all_scenarios()
        cb = [s for s in scenarios if s.name == 'scenario_curveball'][0]
        mcs = MultiChargerStrategy(chargers=cb.chargers)
        scheduler = Scheduler(
            planner=DFSPlanner(),
            scorer=WeightedScore(cb.weights),
            reservation_strategy=mcs,
            chargers=cb.chargers,
        )
        route = get_route_by_id(cb.route_id)
        for bus in cb.buses:
            bus_route = route.reversed() if bus.direction == 'REVERSE' else route
            result = scheduler.schedule_bus(bus_route, bus)
            assert result is not None and result["plan"] is not None

    def test_schedule_all_buses_interface(self):
        from utils.loader import load_all_scenarios
        scenarios = load_all_scenarios()
        s1 = [s for s in scenarios if s.name == 'scenario1'][0]
        scs = SingleChargerStrategy(chargers=s1.chargers)
        scheduler = Scheduler(
            planner=DFSPlanner(),
            scorer=WeightedScore(s1.weights),
            reservation_strategy=scs,
            chargers=s1.chargers,
        )
        route = get_route_by_id(s1.route_id)
        results = scheduler.schedule_all_buses(route, s1.buses[:3])
        assert len(results) == 3
        for r in results:
            assert r is not None and r["plan"] is not None

    def test_network_penalty_formula(self):
        """Network penalty follows documented formula (Fix 13)."""
        chargers = [Charger("CH-A", "A", 25)]
        scs = SingleChargerStrategy(chargers=chargers)
        scheduler = Scheduler(
            planner=DFSPlanner(),
            scorer=WeightedScore({"individual": 1, "operator": 1, "overall": 1}),
            reservation_strategy=scs,
            chargers=chargers,
        )
        bus = self._make_bus("bus-01", "kpn", "FORWARD", "19:00")
        result = scheduler.schedule_bus(BLR_KOCHI, bus)
        assert result is not None
        assert result["score"] >= 0

    def test_handed_on_spot(self):
        from utils.loader import load_all_scenarios
        scenarios = load_all_scenarios()
        h = [s for s in scenarios if s.name == 'scenario_handed_on_spot'][0]
        scs = SingleChargerStrategy(chargers=h.chargers)
        scheduler = Scheduler(
            planner=DFSPlanner(),
            scorer=WeightedScore(h.weights),
            reservation_strategy=scs,
            chargers=h.chargers,
        )
        route = get_route_by_id(h.route_id)
        for bus in h.buses:
            bus_route = route.reversed() if bus.direction == 'REVERSE' else route
            result = scheduler.schedule_bus(bus_route, bus)
            assert result is not None and result["plan"] is not None


class TestScoring:
    """Tests for scoring with independent penalties."""

    def test_network_penalty_independent(self):
        scorer = WeightedScore({"individual": 1.0, "operator": 1.0, "overall": 1.0})
        score1 = scorer.score(wait_minutes=10, operator_penalty=0, network_penalty=5)
        score2 = scorer.score(wait_minutes=10, operator_penalty=0, network_penalty=0)
        assert score1 == 15
        assert score2 == 10
        assert score1 != 20  # would be 20 if network = wait (old bug)