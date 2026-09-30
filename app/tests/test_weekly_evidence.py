"""📊 The Sunday evidence report: the /performance numbers, and what CHANGED."""
from datetime import datetime

import weekly_evidence as W

NOW = datetime(2026, 10, 4, 20, 5, tzinfo=W.TZ)          # a Sunday, after 20:00


def _board(s6_n=18, s6_per=4.26, s5_tag="no edge", s5_zh="無優勢"):
    return {"engines": [
        {"key": "s6", "zh": "美股回檔", "unit": "pct", "n": s6_n, "per_trade": s6_per,
         "verdict": {"tag": "too few", "zh": "樣本不足"}},
        {"key": "s5", "zh": "順勢回檔", "unit": "pct", "n": 187, "per_trade": -0.43,
         "verdict": {"tag": s5_tag, "zh": s5_zh}},
        {"key": "zone", "zh": "供需區", "unit": "R", "n": 1510, "per_trade": -0.349,
         "verdict": {"tag": "probably negative", "zh": "偏負"}},
        {"key": "vegas", "zh": "隧道翻多", "unit": "horizon", "n": 107, "per_trade": 1.23,
         "up_pct": 47, "horizon": "24", "verdict": {}},
    ]}


def test_it_is_sent_once_a_week_on_sunday_evening():
    assert W.due({}, NOW)
    assert not W.due({"last_week": W.week_key(NOW)}, NOW)
    assert not W.due({}, NOW.replace(hour=19))
    assert not W.due({}, NOW.replace(day=3))              # Saturday


def test_the_first_report_says_changes_start_next_week():
    msg = W.build(_board(), {}, {}, NOW)
    assert "第一份報告" in msg and "美股回檔：18 筆 · 每筆 +4.26% · 樣本不足" in msg
    assert "只觀察、不是交易" in msg and "不是投資建議" in msg


def test_new_trades_verdict_flips_and_visible_moves_are_reported():
    prev = W.snapshot(_board(s6_n=15, s6_per=3.90, s5_tag="probably positive", s5_zh="偏正"))
    msg = W.build(_board(s5_tag="no edge", s5_zh="無優勢"), prev,
                  {"seq": 9, "hash": "0123456789abcdefXX", "week_events": 4}, NOW)
    assert "美股回檔：18 筆（本週 +3）" in msg
    assert "• 順勢回檔：偏正 → 無優勢" in msg
    assert "• 美股回檔：每筆 +3.90% → +4.26%" in msg
    assert "供需區：1510 筆（本週沒有新結算）" in msg
    assert "🔐 紀錄指紋 #9 · 0123456789abcdef（本週新增 4 筆）" in msg


def test_an_unchanged_number_is_not_reported_as_a_change():
    prev = W.snapshot(_board(s6_n=15))
    msg = W.build(_board(), prev, {}, NOW)
    assert "+4.26% → +4.26%" not in msg and "本週沒有任何引擎的判讀改變" in msg


def test_it_reads_the_same_numbers_as_the_performance_page():
    import inspect
    assert "forward_record.board(" in inspect.getsource(W.tick)


def test_only_a_confirmed_send_marks_the_week_done(monkeypatch, tmp_path):
    import forward_record
    monkeypatch.setattr(W, "STATE_FILE", str(tmp_path / "w.json"))
    monkeypatch.setattr(forward_record, "board", lambda trade_limit=0: _board())
    monkeypatch.setattr(W, "_ledger_info", lambda since: {})
    monkeypatch.setattr(W.telegram_utils, "send_message", lambda *a, **k: False)
    assert W.tick(NOW.timestamp()) is False and W._load() == {}
    monkeypatch.setattr(W.telegram_utils, "send_message", lambda *a, **k: True)
    assert W.tick(NOW.timestamp()) is True and W._load()["last_week"] == W.week_key(NOW)


def test_the_report_says_what_reaches_the_phone():
    """phone_gate's one line rides along, so a quiet phone is explained weekly."""
    import weekly_evidence as WE
    from datetime import datetime
    msg = WE.build({"engines": []}, {}, {}, datetime(2026, 10, 4, 20, tzinfo=WE.TZ),
                   phone="目前沒有策略通過，手機只會收到系統異常通知")
    assert "📲 目前沒有策略通過" in msg
    assert "📲" not in WE.build({"engines": []}, {}, {}, datetime(2026, 10, 4, 20, tzinfo=WE.TZ))
