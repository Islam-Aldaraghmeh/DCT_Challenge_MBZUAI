"""Flight -> hotel simulator. Start with:  sim = Simulator.load()"""
from simulator.simulator import Simulator
from simulator.simulation import ChangeResult
from simulator.changes import (add_country, add_event, add_route, disable_route, enable_route, remove_country,
                               reset_route, set_length_of_stay, set_load_factor, set_pattern, set_seats,
                               set_transfer_share)
from simulator.scenario import Scenario
from simulator.result import Result

__all__ = ["Simulator", "ChangeResult", "add_route", "disable_route", "enable_route", "reset_route", "set_pattern",
           "set_seats", "set_load_factor", "set_transfer_share", "add_country", "remove_country",
           "set_length_of_stay", "add_event", "Scenario", "Result"]
