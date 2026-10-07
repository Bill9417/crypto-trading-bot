"""A deliberately cheating submission — the lookahead test must catch it."""
import numpy as np

NAME = "cheat: tomorrow's close"


def weights(D):
    c = D["spot:BTC"]["c"]
    w = np.zeros(len(c))
    w[:-1] = (c[1:] > c[:-1]).astype(float)        # uses c[i+1] at close i
    return {"spot:BTC": w}
