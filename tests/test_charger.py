"""Tests for Charger model and resolution (Fix 1: Charger as First-Class Entity)."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.charger import Charger, resolve_charger, get_chargers_for_station


class TestChargerModel:
    """Tests for Charger dataclass."""

    def test_charger_creation(self):
        """Test basic Charger creation."""
        c = Charger(id="CH-A", station_id="A", charge_minutes=25)
        assert c.id == "CH-A"
        assert c.station_id == "A"
        assert c.charge_minutes == 25

    def test_charger_default_minutes(self):
        """Test that charge_minutes defaults to 25."""
        c = Charger(id="CH-A", station_id="A")
        assert c.charge_minutes == 25

    def test_charger_varying_minutes(self):
        """Test chargers with different charge durations."""
        c1 = Charger(id="CH-E", station_id="E", charge_minutes=20)
        c2 = Charger(id="CH-F", station_id="F", charge_minutes=30)
        assert c1.charge_minutes == 20
        assert c2.charge_minutes == 30


class TestResolveCharger:
    """Tests for resolve_charger() function."""

    def test_single_charger_station(self):
        """Test resolving a charger at a station with one charger."""
        chargers = [Charger("CH-A", "A", 25)]
        result = resolve_charger(chargers, "A")
        assert result is not None
        assert result.id == "CH-A"
        assert result.charge_minutes == 25

    def test_multi_charger_station_default(self):
        """Test resolving default charger at multi-charger station."""
        chargers = [
            Charger("CH-B1", "B", 25),
            Charger("CH-B2", "B", 30),
        ]
        result = resolve_charger(chargers, "B", charger_index=0)
        assert result is not None
        assert result.id == "CH-B1"

        result2 = resolve_charger(chargers, "B", charger_index=1)
        assert result2 is not None
        assert result2.id == "CH-B2"

    def test_missing_station(self):
        """Test resolving a charger at a station with no chargers."""
        result = resolve_charger([], "X")
        assert result is None

    def test_out_of_bounds_index(self):
        """Test that out-of-bounds charger index falls back to last."""
        chargers = [Charger("CH-A", "A", 25)]
        result = resolve_charger(chargers, "A", charger_index=5)
        assert result is not None
        assert result.id == "CH-A"


class TestGetChargersForStation:
    """Tests for get_chargers_for_station() function."""

    def test_single_charger(self):
        """Test getting chargers for single-charger station."""
        chargers = [Charger("CH-A", "A", 25)]
        result = get_chargers_for_station(chargers, "A")
        assert len(result) == 1
        assert result[0].id == "CH-A"

    def test_multi_charger(self):
        """Test getting chargers for multi-charger station."""
        chargers = [
            Charger("CH-B1", "B", 25),
            Charger("CH-B2", "B", 25),
        ]
        result = get_chargers_for_station(chargers, "B")
        assert len(result) == 2

    def test_no_chargers(self):
        """Test getting chargers for station with none."""
        chargers = [Charger("CH-A", "A", 25)]
        result = get_chargers_for_station(chargers, "Z")
        assert result == []

    def test_curveball_station_b(self):
        """Test curveball scenario station B (2 chargers)."""
        chargers = [
            Charger("CH-B1", "B", 25),
            Charger("CH-B2", "B", 25),
        ]
        result = get_chargers_for_station(chargers, "B")
        assert len(result) == 2
        assert result[0].id == "CH-B1"
        assert result[1].id == "CH-B2"