"""The simulator's parts, from the project's model store (model_store.py builds anything missing)."""
import model_store as store

PARTS = {"flight_grid": "data/flight_grid", "hotel": "data/hotel_train", "departure": "hotel/departure",
         "flight": "flight/p2p_simulator", "flight_bridge": "bridge/model", "bridge_draws": "bridge/draws",
         "baseline_arrivals": "simulator/baseline_arrivals",
         "backtest_hotel": "backtest/hotel", "backtest_flight": "backtest/flight"}


def load_parts(retrain=False, verbose=True):
    """retrain: rebuild the simulator's own models (flight model, bridge, baseline forecast) first."""
    if retrain:
        store.discard(["flight/p2p_simulator", "bridge/table", "simulator/baseline_arrivals"])
    parts = {key: store.load(name, verbose) for key, name in PARTS.items()}
    try:
        parts["hotel_test"] = store.load("data/hotel_test", verbose)
    except FileNotFoundError:
        parts["hotel_test"] = None
    return parts
