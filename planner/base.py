from abc import ABC, abstractmethod


class PlannerStrategy(ABC):

    @abstractmethod
    def generate_plans(self, route, bus):
        pass
