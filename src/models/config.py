"""Static configuration classes: the building and its elevators.

Mirrors docs/CONTRACT.md sections 3-7. Also runs on MicroPython, so this
module uses plain classes only and never reads files.
"""

import math


class ConfigError(Exception):
    """The configuration breaks a rule of the contract."""


class Floors:
    """A set of floors, kept as a sorted list."""

    def __init__(self, values):
        self.values = sorted(values)

    @classmethod
    def from_json(cls, data):
        """Build from {"min": a, "max": b} (inclusive) or from a list of floors."""
        if isinstance(data, dict):
            if data["max"] < data["min"]:
                raise ConfigError(
                    "floors: max ({}) is below min ({})".format(data["max"], data["min"])
                )
            return cls(range(data["min"], data["max"] + 1))
        return cls(data)

    def contains(self, floor):
        return floor in self.values

    def lowest(self):
        return self.values[0]

    def highest(self):
        return self.values[-1]


class BoardingTime:
    """Boarding (or alighting) time of one passenger: a clipped normal variable."""

    def __init__(self, mean, std, min):
        self.mean = mean
        self.std = std
        self.min = min

    def sample(self, rng):
        """Draw one time in seconds, never below min."""
        return max(self.min, rng.gauss(self.mean, self.std))


class ElevatorSpec:
    """Static data of one elevator."""

    def __init__(self, id, floors, initial_floor, max_weight_kg, max_persons,
                 door_open_s, door_close_s, max_speed, acceleration, boarding):
        self.id = id
        self.floors = floors
        self.initial_floor = initial_floor
        self.max_weight_kg = max_weight_kg
        self.max_persons = max_persons
        self.door_open_s = door_open_s
        self.door_close_s = door_close_s
        self.max_speed = max_speed
        self.acceleration = acceleration
        self.boarding = boarding

    @classmethod
    def from_json(cls, data):
        boarding = data["boarding_time_s"]
        return cls(
            id=data["id"],
            floors=Floors.from_json(data["floors"]),
            initial_floor=data["initial_floor"],
            max_weight_kg=data["max_weight_kg"],
            max_persons=data["max_persons"],
            door_open_s=data["door_open_s"],
            door_close_s=data["door_close_s"],
            max_speed=data["max_speed_floors_per_s"],
            acceleration=data["acceleration_floors_per_s2"],
            boarding=BoardingTime(boarding["mean"], boarding["std"], boarding["min"]),
        )

    def serves(self, floor):
        return self.floors.contains(floor)

    def travel_time(self, from_floor, to_floor):
        """Seconds between two floors: accelerate, cruise, decelerate."""
        d = abs(to_floor - from_floor)
        v = self.max_speed
        a = self.acceleration
        if d >= v * v / a:
            return d / v + v / a
        # Too short to reach full speed: accelerate halfway, then decelerate.
        return 2 * math.sqrt(d / a)

    def motion_at(self, distance, elapsed):
        """Position and speed on a trip of `distance` floors, `elapsed` seconds after leaving.

        Same motion model as travel_time. Returns (floors travelled, floors per second);
        before leaving it is (0, 0), after arriving (distance, 0).
        """
        v = self.max_speed
        a = self.acceleration
        if distance >= v * v / a:
            peak = v
            cruise_s = (distance - v * v / a) / v
        else:
            peak = math.sqrt(a * distance)
            cruise_s = 0.0
        accel_s = peak / a
        total_s = 2 * accel_s + cruise_s
        t = min(max(elapsed, 0.0), total_s)
        if t <= accel_s:
            return a * t * t / 2, a * t
        if t <= accel_s + cruise_s:
            return peak * peak / (2 * a) + peak * (t - accel_s), peak
        remaining = total_s - t
        return distance - a * remaining * remaining / 2, a * remaining

    def braking_distance(self, speed):
        """Floors needed to stop from `speed`, at the constant deceleration."""
        return speed * speed / (2 * self.acceleration)

    def expected_dwell_time(self, n_passengers):
        """Expected seconds of a stop where n passengers board or alight."""
        return self.door_open_s + n_passengers * self.boarding.mean + self.door_close_s


class BuildingMetadata:
    """Optional hints about the building. Absent fields are None."""

    def __init__(self, building_type=None, lobby_floor=None, occupants=None,
                 timezone=None, notes=None):
        self.building_type = building_type
        self.lobby_floor = lobby_floor
        self.occupants = occupants
        self.timezone = timezone
        self.notes = notes


class Building:
    """The building and all its elevators."""

    def __init__(self, name, floors, elevators, address=None, metadata=None):
        self.name = name
        self.address = address
        self.floors = floors
        self.metadata = metadata if metadata is not None else BuildingMetadata()
        self.elevators = elevators

    @classmethod
    def from_json(cls, data):
        return cls(
            name=data["name"],
            floors=Floors.from_json(data["floors"]),
            elevators=[ElevatorSpec.from_json(e) for e in data["elevators"]],
            address=data.get("address"),
            metadata=BuildingMetadata(**data.get("metadata", {})),
        )

    def get_elevator(self, elevator_id):
        for elevator in self.elevators:
            if elevator.id == elevator_id:
                return elevator
        raise KeyError(elevator_id)

    def eligible_elevators(self, src, dst):
        """Elevators that stop at both floors."""
        return [e for e in self.elevators if e.serves(src) and e.serves(dst)]


class SimulationConfig:
    """Root of the configuration file."""

    def __init__(self, seed, building):
        self.seed = seed
        self.building = building

    @classmethod
    def from_json(cls, data):
        config = cls(data["seed"], Building.from_json(data["building"]))
        config.validate()
        return config

    def validate(self):
        """Check the configuration rules of contract section 13.

        Rule 4 (max >= min) is checked in Floors.from_json. Rules 6 and 8
        concern requests and responses, not the configuration.
        """
        building = self.building
        seen_ids = set()
        for e in building.elevators:
            if e.id in seen_ids:  # rule 1
                raise ConfigError("duplicate elevator id: {}".format(e.id))
            seen_ids.add(e.id)
            for floor in e.floors.values:  # rule 2
                if not building.floors.contains(floor):
                    raise ConfigError(
                        "elevator {}: floor {} is not in the building".format(e.id, floor)
                    )
            if not e.serves(e.initial_floor):  # rule 3
                raise ConfigError(
                    "elevator {}: initial_floor {} is not served".format(e.id, e.initial_floor)
                )
            if e.boarding.min > e.boarding.mean:  # rule 5
                raise ConfigError("elevator {}: boarding min is above mean".format(e.id))
        lobby = building.metadata.lobby_floor
        if lobby is not None and not building.floors.contains(lobby):  # rule 7
            raise ConfigError("lobby_floor {} is not in the building".format(lobby))
