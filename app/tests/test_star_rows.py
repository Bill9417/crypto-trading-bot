"""⭐ 高品質 on every signal board, and 精準模式 (2026-09-28).

Owner: 「Every section should have 高品質 high quality on dashboard」, then
「modify the strategy to have much more precise signal on dashboard」.
Each board's ⭐ is ITS OWN measured cut, read from its own payload — never a
threshold copied into the page, never a star on a board that measured none.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDX = os.path.join(HERE, "templates", "index.html")


def _src():
    with open(IDX, encoding="utf-8") as f:
        return f.read()


def _card(card):
    s = _src()
    i = s.index(f'data-card="{card}"')
    return s[i:s.index("</script>", s.index("</section>", i))]


def test_every_signal_board_has_a_star_row():
    for card, box in (("oi", "oi-top"), ("zones", "zone-top"), ("flips", "flip-top"), ("vegas", "vegas-top"),
                      ("thrust", "thrust-top"), ("czsc", "czsc-top"), ("radar", "radar-top")):
        assert f'id="{box}"' in _card(card), f"{card} has no ⭐ row"


def test_the_volume_boards_read_their_own_ladder():
    for card in ("vegas", "thrust"):
        c = _card(card)
        assert "wolfBestRung(" in c and ".dose" in c, f"{card}'s ⭐ is not its own dose ladder"
        code = "\n".join(line.split("//")[0] for line in c.split("\n"))
        assert not re.search(r"vol_mult\)\s*>=\s*\d", code), f"{card} copies a volume threshold into the page"


def test_flips_star_the_tier_the_alert_already_stars():
    c = _card("flips")
    assert "r.full_setup" in c and "measured_seq" in c


def test_boards_that_measured_nothing_say_so_instead_of_starring():
    assert "every horizon loses to a random entry" in _card("czsc")
    radar = _card("radar")
    assert "/api/followthrough" in radar and "k.kind === 'mover'" in radar


def test_best_rung_is_none_when_no_rung_is_positive():
    s = _src()
    i = s.index("window.wolfBestRung = function")
    body = s[i:s.index("};", i) + 2]
    assert "best[1] > 0 ? best : null" in body


def test_precision_mode_is_on_by_default_and_never_hides_a_star_row():
    s = _src()
    assert 'id="zn-precise"' in s and "v === null ? true" in s, "precision mode is not on by default"
    rule = s[s.index("html.wolf-precise #oi-row"):]
    rule = rule[:rule.index("{")]
    assert "-top" not in rule, "precision mode hides a ⭐ row"
    for strip in ("#oi-row", "#zone-row", "#flip-row", "#vegas-row", "#thrust-row", "#czsc-row", "#radar-row"):
        assert strip in rule, f"precision mode leaves {strip} up"
    # 2026-10-02: the mode is named for what it shows — each board's BEST
    # FILTER — and its note says whether any is proven (star_evidence).
    assert "T('最佳篩選', 'Best filters')" in s and "T('只看最佳篩選', 'Best filters only')" in s
    assert "T('實測都還沒有證明會賺', 'None is proven to make money yet')" in s
