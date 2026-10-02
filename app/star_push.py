"""
📲 ⭐ 看板高品質 → the phone. Owner, 2026-10-01: 「I wanna high quality on
dashboard that I can receive」.

WHAT IS SENT is exactly what the dashboard stars under 「⭐ 只看高品質」, by the
same rule each board's card applies, read from the same sources the page reads:

    供需區       做多 + 上方無壓            side != short and blue_sky
    壓力翻支撐   完整型態                    full_setup
    隧道翻多     量能 ≥ 最好的一階           vol_mult ≥ best positive rung (vegas_reclaim.MEASURED)
    隧道上方爆量 量能 ≥ 最好的一階           vol_mult ≥ best positive rung (vol_thrust.MEASURED)
    OI 異常      罕見 + 規模 + 持續          quality tier == "top"

(動能雷達 and 中樞 star nothing on the page — no measured cut — so they send
nothing here.)

EVERY MESSAGE CARRIES ITS RECORD. A ⭐ is the board's best measured cut, not a
proven edge; on 2026-09-30 an audit found none of these tiers clear of zero
after costs going forward, and that is why they stopped reaching the phone.
They reach it again because the owner asked for them — so each notification
says, in the line under the plan, what that cut has actually done, in the
same numbers the dashboard's ⭐ row prints. A filter is never sent dressed as
a promise.

Each board can be switched off per phone (📲 menu → web_push prefs); all are
on until then. Sends run in a background thread: a push never delays the
sweep that found the signal.
"""
import threading

BOARDS = {
    "zone": ("供需區", "Supply/demand zone"),
    "flip": ("壓力翻支撐", "Resistance-to-support flip"),
    "vegas": ("隧道翻多", "Tunnel reclaim"),
    "thrust": ("隧道上方爆量", "Volume thrust"),
    "oi": ("OI 異常", "OI anomaly"),
}


def _r(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{v:+.2f}R"


def _px(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{v:,.6g}" if v >= 1000 else f"{v:.6g}"


def _dist(entry, level) -> float:
    try:
        e, x = float(entry), float(level)
        return (x / e - 1) * 100 if e > 0 else None
    except (TypeError, ValueError):
        return None


def best_rung(ladder):
    """The dashboard's wolfBestRung: (threshold, mean R, n) of the best rung
    whose mean measured above zero, else None."""
    best = None
    for x in ladder or []:
        if x and x[1] is not None and (best is None or x[1] > best[1]):
            best = x
    return tuple(best) if best and best[1] > 0 else None


def _dose(board: str):
    if board == "vegas":
        import vegas_reclaim as V
        return (V.MEASURED or {}).get("dose")
    import vol_thrust as VT
    return (VT.MEASURED or {}).get("dose")


# ── the rule: the same one the dashboard's ⭐ row applies ───────────────────
def is_star(board: str, sig: dict) -> bool:
    sig = sig or {}
    if board == "zone":
        return sig.get("side") != "short" and sig.get("blue_sky") is True
    if board == "flip":
        return bool(sig.get("full_setup"))
    if board in ("vegas", "thrust"):
        rung = best_rung(_dose(board))
        vm = sig.get("vol_mult")
        return bool(rung) and isinstance(vm, (int, float)) and vm >= rung[0]
    if board == "oi":
        return ((sig.get("quality") or {}).get("tier")) == "top"
    return False


# ── the record: what the dashboard's ⭐ row says this cut has done ──────────
def record(board: str) -> tuple:
    """(zh, en) — the same numbers the ⭐ row prints, read where it reads them."""
    if board == "zone":
        import zone_outcomes as Z
        st = (Z.web_view() or {}).get("stats") or {}
        bl, al = st.get("blue") or {}, st.get("all") or {}
        if not bl.get("n"):
            return "實盤紀錄還沒有這一刀", "no live record for this cut yet"
        ci = bl.get("ci") or [None, None]
        open_ = ci[0] is not None and ci[0] <= 0 <= ci[1]
        zh = (f"實盤 {bl['n']} 筆 {_r(bl.get('exp'))}/筆" + (f"（全部 {_r(al.get('exp'))}）" if al.get("n") else "")
              + ("，區間含 0 —— 還沒證明會賺" if open_ else ""))
        en = (f"live book {bl['n']} trades {_r(bl.get('exp'))}/trade" + (f" (all {_r(al.get('exp'))})" if al.get("n") else "")
              + (", interval includes 0 — not proven" if open_ else ""))
        return zh, en
    if board == "flip":
        import breakout_flip as BF
        import flip_outcomes as FO
        sq = BF.MEASURED_SEQ or {}
        al = ((FO.web_view() or {}).get("stats") or {}).get("all") or {}
        zh = f"回放 {sq.get('n')} 筆 {_r(sq.get('exp'))}"
        en = f"replay {sq.get('n')} trades {_r(sq.get('exp'))}"
        if sq.get("lift") is not None:
            zh += f"，只比其他翻轉多 {_r(sq['lift'])}（分不出來）"
            en += f", only {_r(sq['lift'])} over the rest (indistinguishable)"
        if al.get("n"):
            zh += f"；實盤全部 {_r(al.get('exp'))}"
            en += f"; live book {_r(al.get('exp'))}"
        return zh, en
    if board in ("vegas", "thrust"):
        rung = best_rung(_dose(board))
        if not rung:
            return "量能劑量沒有一階是正的", "no rung of the volume ladder measured above zero"
        return (f"量能 ≥ {rung[0]:g}× 這一階：{rung[2]} 筆 {_r(rung[1])}/筆（觀察用，沒有進出場）",
                f"volume ≥ {rung[0]:g}× rung: {rung[2]} trades {_r(rung[1])}/trade (observe-only, no entry/exit)")
    if board == "oi":
        return "罕見 + 規模 + 持續 —— 是篩選條件，不是勝率", "rare + size + persistent — a filter, not a win rate"
    return "", ""


# ── the message ─────────────────────────────────────────────────────────────
def texts(board: str, sig: dict) -> tuple:
    """({"zh": (title, body), "en": (title, body)}, url)."""
    zh_name, en_name = BOARDS[board]
    base = sig.get("base") or str(sig.get("symbol") or "").split("/")[0].replace("USDT", "")
    # WHAT THIS CUT HAS DONE GOING FORWARD (star_evidence), not the replay it
    # was picked on: since 2026-10-02 the ⭐ says its verdict in the title —
    # ⭐ proven · 🔎 unproven · ⚠️ measured losing.
    import star_evidence
    ev = star_evidence.all_boards().get(board) or {}
    mark = {"proven": "⭐", "losing": "⚠️"}.get(ev.get("verdict"), "🔎")
    rec_zh, rec_en = (ev.get("zh") or record(board)[0]), (ev.get("en") or record(board)[1])
    if board == "oi":
        import crowd_radar as CR
        head_zh = CR.HEAD_ZH.get(sig.get("state"), "OI 異常").split(" ", 1)[-1]
        read_zh = CR.READ_ZH.get(sig.get("state"), "")
        read_en = str(sig.get("state") or "").replace("_", " ")
        oi, px = sig.get("oi_pct"), sig.get("px_pct")
        span = sig.get("span_h")
        line_zh = (f"{read_zh} · OI {oi:+.1f}%" if isinstance(oi, (int, float)) else read_zh) + \
                  (f"（{span:g} 小時）" if isinstance(span, (int, float)) else "") + \
                  (f" · 價格 {px:+.1f}%" if isinstance(px, (int, float)) else "")
        line_en = (f"{read_en} · OI {oi:+.1f}%" if isinstance(oi, (int, float)) else read_en) + \
                  (f" ({span:g}h)" if isinstance(span, (int, float)) else "") + \
                  (f" · price {px:+.1f}%" if isinstance(px, (int, float)) else "")
        return ({"zh": (f"{mark} {head_zh} {base} · {zh_name}", f"{line_zh}\n{rec_zh}"),
                 "en": (f"{mark} {en_name} {base}", f"{line_en}\n{rec_en}")}, f"/coin/{base}")
    short = sig.get("side") == "short"
    side_zh, side_en = ("做空", "Short") if short else ("做多", "Long")
    if board in ("zone", "flip"):
        pl = sig.get("plan") or {}
        e = pl.get("entry") if pl.get("entry") is not None else sig.get("entry")
        sl = pl.get("sl") if pl.get("sl") is not None else sig.get("sl")
        tp = pl.get("tp") if pl.get("tp") is not None else sig.get("tp")
        rr = pl.get("rr") if pl.get("rr") is not None else sig.get("rr")
        ds, dt = _dist(e, sl), _dist(e, tp)
        line_zh = (f"進場 {_px(e)} · 停損 {_px(sl)}" + (f"（{ds:+.1f}%）" if ds is not None else "") +
                   f" · 目標 {_px(tp)}" + (f"（{dt:+.1f}%）" if dt is not None else "") +
                   (f" · {rr:g}R" if isinstance(rr, (int, float)) else ""))
        line_en = (f"Entry {_px(e)} · stop {_px(sl)}" + (f" ({ds:+.1f}%)" if ds is not None else "") +
                   f" · target {_px(tp)}" + (f" ({dt:+.1f}%)" if dt is not None else "") +
                   (f" · {rr:g}R" if isinstance(rr, (int, float)) else ""))
    else:                                    # vegas / thrust: observe-only, no plan
        px = sig.get("fire_px") or sig.get("close") or sig.get("price")
        vm = sig.get("vol_mult")
        line_zh = f"發出時 {_px(px)} · 量能 {vm:.1f}×" if isinstance(vm, (int, float)) else f"發出時 {_px(px)}"
        line_en = f"At alert {_px(px)} · volume {vm:.1f}×" if isinstance(vm, (int, float)) else f"At alert {_px(px)}"
    return ({"zh": (f"{mark} {side_zh} {base} · {zh_name}", f"{line_zh}\n{rec_zh}"),
             "en": (f"{mark} {side_en} {base} · {en_name}", f"{line_en}\n{rec_en}")}, f"/coin/{base}")


def _key(board: str, sig: dict) -> str:
    """One push per COIN per board inside notify_once's window (6 h). Keyed
    per signal, the first night sent TRX and MAGMA three times each: a
    persistent build changes state, a flip re-forms on the next bar."""
    return f"star:{board}:{sig.get('symbol')}"


def _send(board: str, sig: dict) -> bool:
    try:
        import web_push
        tx, url = texts(board, sig)
        title, body = tx["zh"]
        import star_evidence
        return web_push.notify_once(_key(board, sig), title, body, url, background=False,
                                    texts=tx, kind="star", pref=board,
                                    pref_default=star_evidence.ok(board))
    except Exception as exc:  # noqa: BLE001 — runs in its own thread: say so, never raise
        print(f"[star-push] {board} send failed: {exc}")
        return False


def offer(board: str, sig: dict, background: bool = True) -> bool:
    """One board signal → the phones that want this board, when it is a ⭐.
    Never raises."""
    try:
        if board not in BOARDS or not is_star(board, sig):
            return False
        import web_push
        if not web_push._live() or not web_push.count():
            return False
        if background:
            threading.Thread(target=_send, args=(board, dict(sig)), name="star-push", daemon=True).start()
            return True
        return _send(board, sig)
    except Exception as exc:  # noqa: BLE001 — a push never costs a signal
        print(f"[star-push] {board} failed: {exc}")
        return False
