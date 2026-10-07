"""Indicators every arena strategy can share — causal (value at i uses bars <= i)."""
import numpy as np


def sma(x, n):
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def ema(x, n):
    x = np.asarray(x, dtype=float)
    out = np.empty(len(x))
    k = 2.0 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = x[i] * k + out[i - 1] * (1 - k)
    return out


def rsi(c, n=2):
    """Wilder RSI; n=2 matches S6/S7's RSI(2) exactly."""
    c = np.asarray(c, dtype=float)
    out = np.full(len(c), 50.0)
    au = ad = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0.0), max(-d, 0.0)
        if i == 1:
            au, ad = up, dn
        else:
            au = (up + au * (n - 1)) / n
            ad = (dn + ad * (n - 1)) / n
        out[i] = 100 - 100 / (1 + au / (ad if ad else 1e-12))
    return out


def atr(h, l, c, n=14):
    h, l, c = (np.asarray(a, dtype=float) for a in (h, l, c))
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    out = np.full(len(c), np.nan)
    if len(c) > n:
        a = tr[1:n + 1].mean()
        out[n] = a
        for i in range(n + 1, len(c)):
            a = (a * (n - 1) + tr[i]) / n
            out[i] = a
    return out


def rolling_max(x, n):
    """max of the PRIOR n values (excludes i) — a breakout compares against these."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(n, len(x)):
        out[i] = x[i - n:i].max()
    return out


def rolling_min(x, n):
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(n, len(x)):
        out[i] = x[i - n:i].min()
    return out


def donchian_state(c, n_in=55, n_out=20):
    """S9's state machine: long from a close above the prior n_in-day high
    until a close below the prior n_out-day low."""
    c = np.asarray(c, dtype=float)
    s = np.zeros(len(c))
    on = False
    for i in range(max(n_in, n_out), len(c)):
        if not on and c[i] > c[i - n_in:i].max():
            on = True
        elif on and c[i] < c[i - n_out:i].min():
            on = False
        s[i] = on
    return s
