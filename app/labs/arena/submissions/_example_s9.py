"""Example submission: S9 itself (BTC/ETH Donchian 55/20). Copy this shape."""
from arena import ind

NAME = "example: S9"


def weights(D):
    return {k: 0.5 * ind.donchian_state(D[k]["c"]) for k in ("spot:BTC", "spot:ETH") if k in D}
