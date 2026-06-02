from scoring.base import ScoringStrategy


class WeightedScore(ScoringStrategy):
    """
    Weighted linear scoring strategy.
    
    Three independent penalty components:
    
    1. **Wait penalty (individual):** Sum of all wait times at charging stations.
       Measures the inconvenience to a single bus.
       
    2. **Operator penalty:** Count of same-operator bus overlaps at stations.
       Prevents all buses from one operator monopolizing a station.
       Each overlapping pair at the same time window incurs a penalty.
       Contention is counted once per bus per station interaction.
       
    3. **Network penalty (congestion):** Measures overall station congestion.
       Uses sum of charger utilization ratios across visited stations.
       This is INDEPENDENT of total_wait (was a bug before where network_penalty = total_wait).
       Station congestion = sum of (occupied_time / total_time_span) per visited station.
       
    Semantics:
    - Lower scores are better.
    - Weights control the relative importance of each component.
    - Default weights (1,1,1) give equal importance to individual, operator, and network factors.
    - Scenario 4 uses operator_weight=2.0 to penalize same-operator clustering more heavily.
    """

    def __init__(self, weights: dict):
        """
        Args:
            weights: dict with keys "individual", "operator", "overall"
                     e.g., {"individual": 1.0, "operator": 1.0, "overall": 1.0}
        """
        self.weights = {
            "individual": weights.get("individual", 1.0),
            "operator": weights.get("operator", 1.0),
            "overall": weights.get("overall", 1.0),
        }

    def score(self, wait_minutes: float, operator_penalty: float,
              network_penalty: float, **kwargs) -> float:
        """
        Compute weighted linear score.
        
        score = individual_weight * wait_minutes
              + operator_weight * operator_penalty
              + overall_weight * network_penalty
        
        Args:
            wait_minutes: Total wait time (individual impact).
            operator_penalty: Same-operator contention count.
            network_penalty: Station congestion metric (0.0 to 1.0+).
            
        Returns:
            float: Combined score (lower is better).
        """
        return (
            self.weights["individual"] * wait_minutes
            + self.weights["operator"] * operator_penalty
            + self.weights["overall"] * network_penalty
        )