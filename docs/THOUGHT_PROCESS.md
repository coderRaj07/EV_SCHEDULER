# Thought Process & Data Modelling

The thinking starts from **state transitions and responsibility boundaries** —
not from classes, OOP, SOLID, or design patterns. The bus scheduler is a case
study in this approach.

---

## The Framework

```
         ┌──────────────────┐
         │     Problem      │
         └────────┬─────────┘
                  ↓
         ┌──────────────────┐
         │     State        │
         └────────┬─────────┘
                  ↓
         ┌──────────────────┐
         │ State Changes    │
         └────────┬─────────┘
                  ↓
         ┌──────────────────┐
         │ Who Causes       │
         │ State Change?    │
         └────────┬─────────┘
                  ↓
         ┌──────────────────┐
         │ Responsibilities │
         └────────┬─────────┘
                  ↓
         ┌──────────────────┐
         │    Classes       │
         └──────────────────┘
```

The starting point is not classes. The starting point is asking:
**What changes over time?**

The answer for the bus scheduler:

- Bus battery (decreases while traveling)
- Bus location (moves along the route)
- Charger occupancy (changes as buses arrive and leave)
- Reservations (accumulate over time)

These are the true moving parts. Everything else is static configuration.

---

## Step 1: Separate Configuration From Runtime State

This is the most important architectural skill.

### Configuration — static, rarely changes

```python
Bus:
  id, operator, range_km, speed_kmph      # Like a database entity

Charger:
  id, station_id, charge_minutes           # Hardware spec

Route:
  segments, distances                      # Fixed geography
```

### Runtime State — changes every simulation step

```python
BusState:
  remaining_range_km       # Decreases while traveling
  distance_since_charge    # Increases while traveling
  bus_range_km             # Constant for this bus type
```

If something changes frequently, create a state object for it. This pattern
appears everywhere:

| Domain | Configuration | Runtime State |
|--------|---------------|---------------|
| Chess | `Piece` | `BoardState` |
| OCPP | `Charger`, `Connector` | `ConnectorStatus`, `TransactionState` |
| Food delivery | `Driver`, `Vehicle` | `DriverLocation`, `CurrentCapacity` |

---

## Step 2: Find Decisions

Ask: *What decisions are being made?*

| # | Decision |
|---|----------|
| 1 | Can the bus reach the next station? |
| 2 | How much charge should the bus take? |
| 3 | Which charger should the bus reserve? |
| 4 | Which charging plan is best? |

These are different decisions. Therefore they need different policies.

---

## Step 3: One Decision = One Strategy

Whenever we find:

```python
if type == ...
elif type == ...
elif type == ...
```

He asks: *Is this actually a strategy?*

Each decision that can change tomorrow gets an interface:

| Decision | Interface | Today | Tomorrow |
|----------|-----------|-------|----------|
| Generate plans | `PlannerStrategy` | `DFSPlanner` | `ORToolsPlanner` |
| Reserve charger | `ReservationStrategy` | `SingleChargerStrategy` | `MultiChargerStrategy` |
| Score plan | `ScoringStrategy` | `WeightedScore` | `PeakAwareScore` |
| Model energy | `ChargingPolicy` | `FullRechargePolicy` | `PartialRechargePolicy` |

Same contract. Different logic. This is the Strategy Pattern — derived not
from knowing the pattern, but from identifying "things that vary."

The same thinking applies to payment gateways (`StripeStrategy` →
`RazorpayStrategy`), pricing (`PeakPricing` → `FlatPricing`), and
authentication (`JwtAuth` → `OAuthAuth`).

---

## Step 4: Find Abstraction Levels

Ask: *What level of detail should each component know?*

```
Planner knows:              stations, distances, BusState, ChargingProfile
Planner does NOT know:      charger IDs, charger counts, charge_minutes

ReservationStrategy knows:  Charger objects, queues, charge_minutes
ReservationStrategy does NOT:  BusState, energy modeling, route planning

Scheduler knows:            Route, Bus, strategy references
Scheduler does NOT know:    how plans are generated, how chargers are selected
```

Planner → Station level.
ReservationStrategy → Charger level.
Different abstractions. Mixing them creates tight coupling.

---

## Step 5: Find the Verb

Take the requirements and underline the verbs:

```
Generate routes
Validate range
Reserve charger
Score plan
Commit reservations
```

Ask: *Who owns this verb?*

| Verb | Owner |
|------|-------|
| Generate plans | `PlannerStrategy.generate()` |
| Validate range | `ChargingPolicy.can_reach()` |
| Reserve charger | `ReservationStrategy.reserve()` |
| Score plan | `ScoringStrategy.score()` |
| Orchestrate / Commit | `Scheduler` |

Classes appear naturally from verbs.

---

## Step 6: Think in Pipelines

A system is a pipeline. Every step transforms data:

```
Input (Bus + Route)
  ↓
Generate station combinations (Planner)
  ↓
Validate energy feasibility (ChargingPolicy)
  ↓
Allocate charger slots (ReservationStrategy)
  ↓
Score and compare (ScoringStrategy)
  ↓
Pick best plan and commit (Scheduler)
  ↓
Output (Timeline + Score)
```

The pipeline immediately reveals component boundaries.

---

## Example: Applying the Same Thinking to Uber

### State
```
Driver location
Passenger location
Ride status
```

### State Changes
```
Driver moves
Ride starts
Ride ends
```

### Decisions
```
Which driver?
How much surge?
Best route?
```

### Abstraction Levels
```
RideMatcher       — doesn't know maps
RoutingService    — doesn't know payments
PaymentService    — doesn't know routes
```

### Pipeline
```
Request Ride
  ↓
Match Driver
  ↓
Calculate Route
  ↓
Start Ride
  ↓
End Ride
  ↓
Payment
```

Only after all of these do classes get defined.

---

## Why DFS Eventually Fails

DFS works for small scenarios (5 buses, 4 stations → ~20 plans per bus).

At scale (1000 buses, 20 stations, 10 chargers per station), DFS generates
millions of combinations — each requiring simulation against reservation state.
It becomes impractical.

The architecture anticipates this. `PlannerStrategy` isolates the
planning axis, so DFS is just one implementation:

```
           PlannerStrategy
                  ▲
                  │
     ┌────────────┴────────────┐
     │                         │
DFSPlanner              ORToolsPlanner
```

No Scheduler, Reservation, Scoring, or Model changes needed.

---

## How OR-Tools Replaces DFS

OR-Tools models charging as decision variables:

```python
x[bus][station] = 1 if bus charges at station, else 0
```

### Constraints

1. **Range feasibility.** A bus cannot charge at two stations it cannot reach
   sequentially given its battery range.

2. **Charger capacity.** At any time, active buses at a station cannot exceed
   charger count. OR-Tools interval variables handle this.

3. **No overlap on same charger.** Two buses cannot occupy the same charger
   simultaneously.

### Objective

Minimize the same weighted score:

```python
Minimize(
    total_wait +
    operator_penalty * operator_weight +
    network_penalty * overall_weight
)
```

The `ChargingPolicy` still answers `can_reach(state, distance)` — OR-Tools
converts those checks into mathematical constraints. `BusState`, `ChargingProfile`,
and `ScoringStrategy` all stay unchanged.

---

## The Data Model Evolution

### Phase 1: Raw Bus objects with hardcoded logic

```python
bus.range_km        # Used directly in planner
bus.speed_kmph      # Used directly in simulation
```

Planner was coupled to Bus fields. Changing energy modelling meant changing
the planner.

### Phase 2: Introduce BusState (abstract energy)

```python
@dataclass
class BusState:
    remaining_range_km: float
    distance_since_charge: float
    bus_range_km: float
```

`ChargingPolicy` operates on `BusState`, not `Bus`. Planner calls
`policy.can_reach(state, distance)` without knowing bus internals.

### Phase 3: Introduce ChargingProfile (abstract charging)

```python
@dataclass
class ChargingProfile:
    energy_restored_fraction: float
    can_charge: bool
```

Planner validates plans at the station level. It never sees chargers.
`ReservationStrategy` later resolves the concrete charger.

### Phase 4: Unified charger-keyed storage

```python
schedule = {
    "CH-A":  [(start, end, bus_id, operator, charger_id, station_id), ...],
    "CH-B1": [(start, end, bus_id, operator, charger_id, station_id), ...],
}
```

Both strategies use the same format. Swapping them is safe.

### Phase 5: Reservation factory with invariant enforcement

```python
Reservation.create(charger_id="CH-B1")
# → station_id automatically derived as "B"
```

Impossible to create a reservation with inconsistent charger/station state.

---

## Summary: State-First Design

For any design problem, answer these seven questions — *before* writing any
code:

```
1. What is configuration?
2. What is runtime state?
3. What changes over time?
4. What decisions exist?
5. What abstraction levels exist?
6. What is the pipeline?
7. Which component owns each decision?
```

If these are answered correctly, the classes become almost obvious. Design
patterns are the *last* step — applied only after state, decisions, and
boundaries are clear.

> State, decisions, and boundaries come first. Design patterns come last.
