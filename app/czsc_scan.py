"""📐 中樞 daily sweep — one pass over the perps, once per UTC day.

Reuses daily_sweep.DailySweep for the three things every daily engine here
needs and keeps getting subtly wrong on its own: the universe filter (Bybit
lists commodities and index products, so symbolType must be FALSY rather than
merely "not a stock"), CLOSED daily bars only (the last daily row is today and
still moving), and one run per UTC day.

TWO STATE FILES, ON PURPOSE, and it is the same split S7 uses:

    czsc_scan_state.json   owned by DailySweep.tick — last_day + the universe
                           readings, written once, atomically.
    czsc_state.json        owned by czsc_crypto — the fires.

daily_sweep's own comment is the reason: "tick() already owns the one atomic
write of this file, and a second writer racing it is how a state file loses
whichever update lost." Sharing one file between the sweep and the board would
put two writers on it within the same second.

OBSERVATION ONLY. `on_fire=None` is passed explicitly, not omitted — the
scaffolding requires it precisely because a copied strategy once inherited a
live executor by accident. This board takes no position: the entry measured no
edge (see czsc_crypto.MEASURED), and the panel says so.
"""
import os
import time

import czsc_crypto as C
import daily_sweep

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "czsc_scan_state.json")
PACE_SEC = float(os.getenv("CZSC_PACE_SEC", "0.12"))
MAX_NAMES = int(os.getenv("CZSC_MAX_NAMES", "60"))
AFTER_MIN_UTC = int(os.getenv("CZSC_AFTER_MIN_UTC", "25"))


class _Book:
    """The shape DailySweep expects of a `book`, for an engine that keeps no
    positions.

    DailySweep was written around strategies that hold something: it asks the
    book what is already open so it can skip those coins. An observation board
    has nothing open and must not skip anything, so `rows` is always empty and
    `held` is therefore always empty — which is the honest answer, not a
    workaround.

    note() forwards to czsc_crypto, which owns its own file and its own atomic
    write. Returning False when nothing was recorded keeps DailySweep's
    "fired" count equal to the number of rows that actually landed.
    """

    def load(self):
        return {"rows": [], "_czsc": C.load_state()}

    def note(self, sig, base, store=None, now_ts=None):
        # `store` is whatever load() returned, so `_czsc` is always there and
        # C.note() mutates it in place for save() to persist.
        #
        # ⚠️ THE FALLBACK WRITES THROUGH. The first version did
        #     store = dict(store or {}, _czsc=st)
        # which rebinds a LOCAL name: DailySweep still holds the original dict
        # and calls save(that), so the row would have been recorded into a
        # state object nothing ever wrote to disk. Unreachable today, and
        # exactly the kind of silent drop that becomes reachable the day
        # someone changes load(). If we had to build the state ourselves, we
        # own persisting it.
        st = (store or {}).get("_czsc")
        own = st is None
        if own:
            st = C.load_state()
        C.note({**sig, "base": base}, state=st, now=now_ts)
        if own:
            C.save_state(st)
        return True

    def save(self, store):
        st = (store or {}).get("_czsc")
        if st is not None:
            C.save_state(st)


class _CzscSweep(daily_sweep.DailySweep):
    def describe(self, sig, base):
        band = f"{sig.get('zd'):.6g}–{sig.get('zg'):.6g}"
        return (f"中樞 {base} {sig.get('kind')} · 區間 {band} · "
                f"離開 {sig.get('push', 0):.1f}×區間高度")


_SWEEP = _CzscSweep(
    tag="czsc", detector=C, book=_Book(), state_file=STATE_FILE,
    # EXPLICIT None. An observation board places nothing; the argument has no
    # default so that a future copy of this file cannot silently inherit one.
    on_fire=None,
    # NOT 0. DailySweep would derive MIN_BARS + 40, and the window is the
    # measurement here (see czsc_crypto.WINDOW): fetching fewer bars than the
    # study read would put a different 中樞 on the card than the one measured.
    candles=int(os.getenv("CZSC_CANDLES", str(C.WINDOW + 5))),
    pace_sec=PACE_SEC, max_names=MAX_NAMES, after_min_utc=AFTER_MIN_UTC)

CANDLES = _SWEEP.candles


def scan_state() -> dict:
    """The sweep's own file — readings and when it last ran. {} if it has
    never run, which the card renders as "not scanned yet" rather than as an
    empty market."""
    try:
        import json
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — missing/corrupt = never run
        return {}


def tick(client=None, now_ts: float = None) -> dict:
    now_ts = now_ts if now_ts is not None else time.time()
    try:
        return _SWEEP.tick(client, now_ts)
    except Exception as exc:  # noqa: BLE001 — never stop the scanner loop
        print(f"[czsc] sweep failed: {exc}")
        return {"error": str(exc)[:200]}
