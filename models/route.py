from dataclasses import dataclass
from enum import Enum


class Direction(Enum):
    FORWARD = "FORWARD"       # Bengaluru -> Kochi
    REVERSE = "REVERSE"       # Kochi -> Bengaluru


@dataclass
class Segment:
    start: str
    end: str
    distance_km: int


@dataclass
class Route:
    id: str
    segments: list[Segment]

    def total_distance(self) -> int:
        return sum(s.distance_km for s in self.segments)

    def get_station_distances(self) -> dict[str, int]:
        """Returns dict of station_name -> cumulative_distance from start."""
        result = {}
        cum = 0
        result[self.segments[0].start] = 0
        for seg in self.segments:
            cum += seg.distance_km
            result[seg.end] = cum
        return result

    def get_stations_between(self) -> list[str]:
        """Returns intermediate stations (excludes start/end)."""
        stations = []
        for seg in self.segments:
            if seg.start not in stations:
                stations.append(seg.start)
        stations.append(self.segments[-1].end)
        # Remove first and last (terminals)
        return stations[1:-1]

    def reversed(self) -> "Route":
        """Returns a new Route going in the opposite direction."""
        new_segments = []
        reversed_stations = [seg.end for seg in self.segments]
        reversed_stations.insert(0, self.segments[0].start)
        reversed_stations = list(reversed(reversed_stations))

        for i in range(len(reversed_stations) - 1):
            new_segments.append(Segment(
                start=reversed_stations[i],
                end=reversed_stations[i + 1],
                distance_km=self.segments[len(self.segments) - 1 - i].distance_km,
            ))

        reverse_id = self.id + "-reverse"
        return Route(id=reverse_id, segments=new_segments)