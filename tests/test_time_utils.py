"""Tests for time utility functions (Fix 7: Time Validation)."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest
from utils.time_utils import minutes_to_time, time_to_minutes


class TestMinutesToTime:
    """Tests for minutes_to_time() function."""

    def test_basic_conversion(self):
        """Test basic conversion from minutes to HH:MM."""
        assert minutes_to_time(0) == "00:00"
        assert minutes_to_time(60) == "01:00"
        assert minutes_to_time(1140) == "19:00"
        assert minutes_to_time(1439) == "23:59"

    def test_midnight_crossing(self):
        """Test times beyond 24:00 (midnight crossing)."""
        assert minutes_to_time(1440) == "24:00"
        assert minutes_to_time(1500) == "25:00"
        assert minutes_to_time(1530) == "25:30"
        assert minutes_to_time(1695) == "28:15"
        assert minutes_to_time(2880) == "48:00"

    def test_negative_minutes(self):
        """Test that negative minutes raise ValueError."""
        with pytest.raises(ValueError, match="negative"):
            minutes_to_time(-1)
        with pytest.raises(ValueError, match="negative"):
            minutes_to_time(-100)


class TestTimeToMinutes:
    """Tests for time_to_minutes() function."""

    def test_basic_conversion(self):
        """Test basic conversion from HH:MM to minutes."""
        assert time_to_minutes("00:00") == 0
        assert time_to_minutes("01:00") == 60
        assert time_to_minutes("19:00") == 1140
        assert time_to_minutes("23:59") == 1439
        assert time_to_minutes("06:00") == 360
        assert time_to_minutes("21:15") == 1275

    def test_no_leading_zeros(self):
        """Test that leading zeros are optional for hours."""
        assert time_to_minutes("6:00") == 360
        assert time_to_minutes("7:30") == 450

    def test_invalid_format(self):
        """Test that invalid formats raise ValueError."""
        with pytest.raises(ValueError):
            time_to_minutes("")
        with pytest.raises(ValueError):
            time_to_minutes("abc")
        with pytest.raises(ValueError):
            time_to_minutes("19:00:00")
        with pytest.raises(ValueError):
            time_to_minutes(123)

    def test_invalid_hours(self):
        """Test that hours > 23 raise ValueError."""
        with pytest.raises(ValueError, match="hours"):
            time_to_minutes("24:00")
        with pytest.raises(ValueError, match="hours"):
            time_to_minutes("25:30")
        with pytest.raises(ValueError, match="hours"):
            time_to_minutes("-1:00")

    def test_invalid_minutes(self):
        """Test that minutes > 59 raise ValueError."""
        with pytest.raises(ValueError, match="minutes"):
            time_to_minutes("19:60")
        with pytest.raises(ValueError, match="minutes"):
            time_to_minutes("19:-1")

    def test_roundtrip(self):
        """Test that converting to minutes and back preserves the time."""
        test_times = ["00:00", "06:30", "12:00", "19:00", "23:59"]
        for t in test_times:
            minutes = time_to_minutes(t)
            result = minutes_to_time(minutes)
            assert result == t, f"Roundtrip failed for {t}: got {result}"

    def test_scenario_times(self):
        """Test times used in actual scenarios."""
        # Scenario 1 departures
        assert time_to_minutes("19:00") == 1140
        assert time_to_minutes("19:15") == 1155
        assert time_to_minutes("21:15") == 1275

        # Scenario 4 departures
        assert time_to_minutes("19:08") == 1148
        assert time_to_minutes("19:16") == 1156

        # Handed on spot
        assert time_to_minutes("06:00") == 360
        assert time_to_minutes("07:00") == 420