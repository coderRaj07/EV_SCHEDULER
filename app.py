import streamlit as st
import os
import sys

# Ensure the package root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.routes import BLR_KOCHI, get_route_for_direction
from utils.loader import load_all_scenarios
from utils.time_utils import minutes_to_time, time_to_minutes
from planner.dfs_planner import DFSPlanner
from scoring.weighted_score import WeightedScore
from reservation.single_charger import SingleChargerStrategy
from scheduler.scheduler import Scheduler
from models.route import Direction

st.set_page_config(
    page_title="Bus Charging Scheduler",
    page_icon="🚌",
    layout="wide",
)

st.title("🚌 Electric Bus Charging Scheduler")

# ── Load all scenarios ──────────────────────────────────────────────
scenarios = load_all_scenarios()

scenario_names = {s.name: s for s in scenarios}
selected_name = st.selectbox(
    "Pick a scenario",
    list(scenario_names.keys()),
    index=0,
    format_func=lambda x: x.replace("_", " ").replace("scenario", "Scenario ").title(),
)

scenario = scenario_names[selected_name]

# Resolve the route for this scenario (data-driven: scenario JSON can specify route_segments).
# Embedded route_segments take priority; fall back to default BLR_KOCHI.
route = scenario.route or BLR_KOCHI

route_desc = " → ".join(
    f"{s.start}({s.distance_km}km)" for s in route.segments
) + f" → {route.segments[-1].end}"

# Show charger-specific info in header
charger_info = ", ".join(
    f"{c.id}({c.charge_minutes}min)" for c in scenario.chargers
) if scenario.chargers else "25min default"

st.markdown(
    f"Route: **{route_desc}**  |  "
    f"Range: 240km  |  Chargers: {charger_info}"
)

# ── Route info sidebar ──────────────────────────────────────────────
with st.sidebar:
    st.subheader("⚙️ Scenario Weights")
    for k, v in scenario.weights.items():
        st.metric(k.capitalize(), v)

    st.subheader("🚏 Route Segments")
    total = 0
    for seg in route.segments:
        total += seg.distance_km
        st.text(f"{seg.start} → {seg.end}: {seg.distance_km} km")
    st.text(f"**Total: {total} km**")
    st.text(f"**Route ID: {scenario.route_id}**")
    st.text(f"**Battery range: 240 km**")
    
    # Charger configuration
    st.subheader("🔌 Charger Config")
    if scenario.chargers:
        for c in scenario.chargers:
            st.text(f"{c.id} @ Station {c.station_id}: {c.charge_minutes} min")
    else:
        st.text("Default: 25 min per station")
    
    charger_count_by_station = {}
    for c in scenario.chargers:
        charger_count_by_station[c.station_id] = charger_count_by_station.get(c.station_id, 0) + 1
    max_chargers = max(charger_count_by_station.values()) if charger_count_by_station else 1
    st.text(f"**Max chargers/station: {max_chargers}**")

# ── Scenario Input Table ────────────────────────────────────────────
st.header(f"📋 Input: {selected_name.replace('_', ' ').replace('scenario', 'Scenario ').title()}")

input_data = []
for bus in scenario.buses:
    direction_label = (
        "Bengaluru → Kochi" if bus.direction == "FORWARD" else "Kochi → Bengaluru"
    )
    input_data.append({
        "Bus ID": bus.id,
        "Operator": bus.operator,
        "Direction": direction_label,
        "Departure": bus.departure,
        "Range (km)": bus.range_km,
    })

st.dataframe(input_data, width='stretch', hide_index=True)

# ── Run scheduler ───────────────────────────────────────────────────
st.header("⚡ Scheduling Results")

# Pass chargers to reservation strategy for charger-aware scheduling
reservation = SingleChargerStrategy(chargers=scenario.chargers)
reservation.reset()

scheduler = Scheduler(
    planner=DFSPlanner(),
    scorer=WeightedScore(scenario.weights),
    reservation_strategy=reservation,
    chargers=scenario.chargers,
)

results = []
for bus in scenario.buses:
    bus_route = get_route_for_direction(route, bus.direction)
    result = scheduler.schedule_bus(bus_route, bus)
    results.append((bus, result))

# ── Per-Bus Timetable ───────────────────────────────────────────────
st.subheader("🚍 Per-Bus Timetable")

tab_labels = [bus.id for bus, _ in results]
tabs = st.tabs(tab_labels)

for idx, (bus, result) in enumerate(results):
    with tabs[idx]:
        if result is None or result.get("plan") is None:
            st.error(f"No valid charging plan found for {bus.id}")
            continue

        direction_label = (
            "Bengaluru → Kochi" if bus.direction == "FORWARD" else "Kochi → Bengaluru"
        )

        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
            st.markdown(f"**Operator:** {bus.operator}")
        with col2:
            st.markdown(f"**Direction:** {direction_label}")
        with col3:
            st.markdown(f"**Departure:** {bus.departure}")

        charging_stations = ', '.join(result['plan']) if result['plan'] else 'None (direct)'
        st.markdown(f"**Charging Stations:** {charging_stations}")
        st.markdown(f"**Score:** {result['score']:.2f}")

        # Timeline table
        timeline = result.get("timeline", [])
        if timeline:
            table_rows = []
            for t in timeline:
                if t["event"] == "depart":
                    label = f"🚀 Depart {t['station']}"
                elif t["event"] == "arrive":
                    label = f"✅ Arrive {t['station']}"
                else:
                    wait_str = f" (wait {t['wait_minutes']}min)" if t["wait_minutes"] > 0 else ""
                    charger_str = t.get("charger_id", "")
                    if charger_str:
                        charger_str = f" @ {charger_str}"
                    label = f"🔌 Charge at {t['station']}{charger_str}{wait_str}"

                table_rows.append({
                    "Event": label,
                    "Arrival": t["arrival_time"],
                    "Start": t["start_time"],
                    "End": t["end_time"],
                    "Wait (min)": t["wait_minutes"],
                })

            st.dataframe(table_rows, width='stretch', hide_index=True)

# ── Per-Station View ────────────────────────────────────────────────
st.subheader("🏢 Per-Station Charging Order")

station_ids = []
# Collect all stations from the route segments
for seg in route.segments:
    if seg.start not in station_ids:
        station_ids.append(seg.start)
    if seg.end not in station_ids:
        station_ids.append(seg.end)
# Filter to intermediate stations (exclude terminals)
terminals = (route.segments[0].start, route.segments[-1].end)
intermediate_stations = [s for s in station_ids if s not in terminals]

station_tabs = st.tabs([f"Station {s}" for s in intermediate_stations])

for idx, station_id in enumerate(intermediate_stations):
    with station_tabs[idx]:
        station_order = reservation.get_station_order(station_id)
        if not station_order:
            st.info(f"No buses charged at Station {station_id}")
            continue

        st.markdown(f"**Charging order at Station {station_id}**")
        rows = []
        for r in station_order:
            rows.append({
                "Order": r["order"],
                "Bus": r["bus_id"],
                "Operator": r["operator"],
                "Charger": r.get("charger_id", ""),
                "Start": minutes_to_time(r["start_minutes"]),
                "End": minutes_to_time(r["end_minutes"]),
            })
        st.dataframe(rows, width='stretch', hide_index=True)

# ── Footer ──────────────────────────────────────────────────────────
st.divider()
st.caption(
    f"Route: {route_desc}. Battery range: 240 km. "
    f"Charger configuration: {charger_info}. "
    "Architecture: Strategy Pattern with charger-level reservations."
)