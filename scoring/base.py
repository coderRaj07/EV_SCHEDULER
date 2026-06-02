from abc import ABC, abstractmethod


class ScoringStrategy(ABC):
    @abstractmethod
    def score(self, wait_minutes: float, operator_penalty: float,
              network_penalty: float, **kwargs) -> float:
        """
        Compute a combined score for a charging plan.
        
        Lower scores are better.
        
        Args:
            wait_minutes: Total wait time across all charging stops (minutes).
            operator_penalty: Penalty for same-operator contention at stations.
            network_penalty: Penalty for station/network congestion.
            **kwargs: Additional scoring factors for extensibility.
            
        Returns:
            float: Combined score (lower is better).
        """
        pass