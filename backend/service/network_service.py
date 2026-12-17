from backend.io.network_parser import parse_network
from backend.service.network_state import NetworkState
from backend.service.errors import (
    InvalidInputError, NetworkNotLoadedError)

_state = None


def load_network(path):
    global _state
    try:
        devices, links = parse_network(path)
    except ValueError as e:
        raise InvalidInputError(str(e)) from None
    except OSError:
        raise InvalidInputError(f"Cannot read file: {path}") from None

    if len(devices) == 0:
        raise InvalidInputError("Network has no devices")

    _state = NetworkState(devices, links)
    return get_network()


def get_state():
    if _state is None:
        raise NetworkNotLoadedError("No network loaded")
    return _state

def get_network():
    state = get_state()
    return [state.devices_info(), state.links_info()]