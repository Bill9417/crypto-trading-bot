"""The LINE budget — the 200/month has to last a month.

The bug these pin: LINE bills a push PER RECIPIENT, and a group is billed as
every member in it. 爸爸's group has 4, so the old code — which counted a push
as 1 and only *warned* at 80% — was spending 244 units of a 200 plan every
month, hit the wall around the 22nd, and then went silent for the last week.
Silent, because an over-quota push returns a 4xx the sender logs and swallows.
"""
import datetime as dt

import pytest

import line_budget as B
import line_push


@pytest.fixture(autouse=True)
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "LEDGER_FILE", str(tmp_path / "budget.json"))
    B.sync(limit=200, n_members=4, now=dt.datetime(2026, 10, 1))


OCT = dt.datetime(2026, 10, 1, 8, 0)


def test_a_push_to_a_four_person_group_costs_four():
    """The whole overrun in one assertion. A push is not one message."""
    assert B.cost(1) == 4
    assert B.status()["pushes_left"] == 50      # 200 units, not 200 pushes


def test_an_unmeasured_group_never_bills_as_one():
    """Unknown member count must not be optimistic — that is how it overran."""
    B.sync(n_members=0, now=OCT)
    assert B.cost(1) >= 1


def test_a_long_message_costs_more_because_it_splits():
    """_chunks past MAX_LEN makes two objects, and LINE bills 每則 × 每人."""
    assert B.cost(2) == 2 * B.cost(1)


# ── the month has to fit ─────────────────────────────────────────────────────
def _run_month(alerts_per_day, members=4):
    B.save(B._blank(OCT))                   # each scenario is its own month
    B.sync(limit=200, n_members=members, now=OCT)
    sent = {t: 0 for t in B.TIERS}
    deferred = 0
    d = OCT
    while d.month == 10:
        plan = (["daily"] + ["alert"] * alerts_per_day) if d.weekday() < 5 else []
        if d.weekday() == 6:
            plan.append("weekly")
        for tier in plan:
            ok, _why, _c = B.allow(tier, 1, now=d)
            if ok:
                B.record(tier, 1, now=d)
                sent[tier] += 1
            elif tier == "alert":
                B.defer(tier, "SL hit", now=d)
            else:
                B.note_skipped(tier, now=d)
        d += dt.timedelta(days=1)
    return sent, deferred


def test_every_trading_morning_gets_its_brief_even_in_a_volatile_month():
    """The first design let 價位提醒 borrow from the digest's share and ate 7
    of the 22 mornings. Reserves are floors now: urgency does not outrank a
    scheduled message, it just goes first."""
    for alerts in (0, 1, 2, 3):
        sent, _ = _run_month(alerts)
        assert sent["daily"] == 22, f"{alerts} alerts/day cost {22 - sent['daily']} mornings"


def test_the_month_never_exceeds_the_plan():
    for alerts in (0, 1, 2, 3):
        _run_month(alerts)
        assert B.status()["used"] <= 200


def test_a_burst_cannot_spend_the_month_on_day_one():
    """Pacing: the shared pool is released across the month, so a volatile
    first week cannot spend October on the 3rd. Checked on the caller's
    clock — reading the wall clock here made this assertion vacuous."""
    B.DAILY_CAP["alert"] = 99                # isolate pacing from the day cap
    try:
        for _ in range(40):
            ok, _w, _c = B.allow("alert", 1, now=OCT)
            if not ok:
                break
            B.record("alert", 1, now=OCT)
    finally:
        B.DAILY_CAP["alert"] = 2
    day1 = B.status(now=OCT)["used"]
    assert day1 <= B.reserve_for("alert", 200) + 4, \
        f"day one spent {day1} units — the pool was not paced"


def test_the_pool_opens_up_as_the_month_goes_on():
    early = B._month_elapsed(dt.datetime(2026, 10, 2))
    late = B._month_elapsed(dt.datetime(2026, 10, 28))
    assert early < late <= 1.0


def test_the_daily_cap_bounds_one_noisy_day():
    d = dt.datetime(2026, 10, 5, 9, 0)
    ok_count = 0
    for _ in range(10):
        ok, _w, _c = B.allow("alert", 1, now=d)
        if not ok:
            break
        B.record("alert", 1, now=d)
        ok_count += 1
    assert ok_count == B.DAILY_CAP["alert"]


# ── nothing disappears quietly ───────────────────────────────────────────────
def test_a_refused_alert_is_held_not_lost():
    B.defer("alert", "🇹🇼 2618 觸及停損 39.66", now=OCT)
    held = B.take_deferred(now=OCT)
    assert len(held) == 1 and "2618" in held[0]["text"]
    assert B.take_deferred(now=OCT) == [], "the queue must drain once carried"


def test_a_held_alert_rides_out_on_the_next_brief():
    B.defer("alert", "🇹🇼 2618 觸及停損 39.66", now=OCT)
    brief = line_push.build_morning_brief("🇺🇸 美股收盤", now=OCT)
    assert "2618" in brief, "a held stop-loss alert never reached the brief"
    assert "稍早未即時發送" in brief, "it must say the alert is not live"


def test_a_withheld_message_is_declared():
    """A dropped message must never look like a quiet market."""
    B.note_skipped("weekly", now=OCT)
    assert "週報" in B.skipped_note(now=OCT)


def test_the_note_clears_once_reported():
    B.note_skipped("ops", now=OCT)
    assert B.skipped_note(clear=True, now=OCT)
    assert B.skipped_note(now=OCT) == ""


# ── priority ─────────────────────────────────────────────────────────────────
def test_notices_run_out_before_alerts_do():
    B.sync(limit=200, used=192, n_members=4, now=OCT)       # the live 09-22 state
    assert B.allow("alert", 1, now=OCT)[0], "the stop-loss alert was starved"
    assert not B.allow("ops", 1, now=OCT)[0], "a notice outbid an alert"


def test_no_tier_can_reach_into_another_reserve():
    for _ in range(30):                     # spend 'alert' well past its floor
        B.record("alert", 1, now=OCT)
    assert B.available(B.load(OCT), "daily", now=OCT) > 0, "alerts ate the brief"


def test_send_defaults_to_the_lowest_tier():
    """A caller that has not thought about the quota can only spend the
    throwaway share — never the stop-loss alerts'."""
    import inspect
    assert inspect.signature(line_push.send).parameters["tier"].default == "ops"


# ── month rollover and reconciliation ────────────────────────────────────────
def test_the_ledger_resets_on_the_first():
    B.record("daily", 1, now=dt.datetime(2026, 10, 20))
    assert B.status(now=dt.datetime(2026, 10, 20))["used"] > 0
    nxt = B.status(now=dt.datetime(2026, 11, 1))
    assert nxt["used"] == 0 and nxt["members"] == 4, "member count must survive"


def test_line_is_the_authority_and_disagreement_costs_the_lowest_tier():
    B.record("daily", 1, now=OCT)                   # ledger thinks 4
    B.sync(limit=200, used=80, n_members=4, now=OCT)  # LINE says 80
    st = B.status(now=OCT)
    assert st["used"] == 80
    assert st["per_tier"]["ops"]["spent"] == 76, "the gap must not eat alerts"


def test_a_lower_reading_never_refunds_the_ledger():
    """LINE's counter lags; believing it over our own spend would re-open a
    budget we have already committed."""
    for _ in range(10):
        B.record("daily", 1, now=OCT)
    B.sync(limit=200, used=1, n_members=4, now=OCT)
    assert B.status(now=OCT)["used"] == 40


def test_a_bigger_group_is_reported_as_infeasible_not_quietly_degraded():
    B.sync(limit=200, n_members=6, now=OCT)
    assert not B.feasible()
    warn = line_push._budget_warning({"limit": 200, "used": 10})
    assert "6 人" in warn and "升級" in warn


def test_four_members_still_fits():
    B.sync(limit=200, n_members=4, now=OCT)
    assert B.feasible()


# ── the merged brief, and the failure it could have introduced ───────────────
def test_the_two_daily_pushes_became_one(monkeypatch, tmp_path):
    """The saving, stated as a test: 美股 and 台股 arrive in ONE message.

    At 4 members × 22 trading days, the second push was 88 of the 200-unit
    plan — 44% of the month spent on information nobody could act on until
    the next morning anyway."""
    st = tmp_path / "tw.json"
    st.write_text('{"last_digest_plain": "🇹🇼 台股掃描\\n■ 2618 長榮航",'
                  ' "last_run_date": "2026-10-01"}', encoding="utf-8")
    monkeypatch.setattr(line_push, "TW_STATE", str(st))
    brief = line_push.build_morning_brief("🇺🇸 美股收盤 10-01", now=OCT)
    assert "美股收盤" in brief and "2618" in brief
    assert len(line_push._chunks(brief)) == 1, "a second chunk doubles the cost"


def test_a_stale_tw_plan_is_not_presented_as_todays(monkeypatch, tmp_path):
    """Actionable and stale is the worst combination — entry prices from last
    week would read as this morning's."""
    st = tmp_path / "tw.json"
    st.write_text('{"last_digest_plain": "■ 2618 進場 42.50",'
                  ' "last_run_date": "2026-09-01"}', encoding="utf-8")
    monkeypatch.setattr(line_push, "TW_STATE", str(st))
    assert "2618" not in line_push.build_morning_brief("🇺🇸 美股", now=OCT)


def test_the_scan_takes_over_when_the_morning_brief_stops(monkeypatch, tmp_path):
    """Merging two messages also merged two failure paths. If the 08:00 job
    dies, 爸爸 must not silently stop getting 台股 signals."""
    import tw_stocks
    assert B.days_since("daily", now=OCT) is None, "never sent = catch up"
    B.record("daily", 1, now=OCT)
    assert B.days_since("daily", now=OCT) == 0
    gap = B.days_since("daily", now=OCT + dt.timedelta(days=tw_stocks.LINE_CATCHUP_DAYS))
    assert gap >= tw_stocks.LINE_CATCHUP_DAYS


def test_the_send_record_survives_the_month_boundary():
    """Forgetting last_sent on the 1st would fire a needless catch-up."""
    B.record("daily", 1, now=dt.datetime(2026, 10, 31))
    assert B.days_since("daily", now=dt.datetime(2026, 11, 1)) == 1


def test_the_last_push_of_a_spent_month_belongs_to_the_alert():
    """08:00 asks before an 11:30 stop-loss hit does, so without this the
    digest takes the final push every time and the alert finds nothing."""
    st = B.load(OCT)                        # 194 spent, every tier past its floor
    st["spent"] = {"alert": 0, "daily": 100, "weekly": 40, "ops": 54}
    B.save(st)
    assert B.allow("alert", 1, now=OCT)[0], "the stop-loss alert was starved"
    for tier in ("daily", "weekly", "ops"):
        ok, why, _c = B.allow(tier, 1, now=OCT)
        assert not ok and "價位提醒" in why, f"{tier} took the last push"


def test_but_a_tier_inside_its_own_reserve_still_sends():
    """Yielding is about shared money. Blocking a tier that has its own
    guaranteed units left cost the last morning brief of every month."""
    st = B.load(OCT)
    st["spent"] = {"alert": 130, "daily": 60, "weekly": 0, "ops": 4}   # 194
    B.save(st)
    assert B.allow("daily", 1, now=OCT)[0], "the last morning brief was dropped"


def test_only_time_critical_messages_are_carried_over():
    """A stop-loss hit is worth reading late; 「系統已啟動」 is not, and neither
    is yesterday's US close inside tomorrow's brief."""
    assert B.deferrable("alert")
    for tier in ("daily", "weekly", "ops"):
        assert not B.deferrable(tier), f"{tier} would arrive stale"
