"""
🧩 Dashboard layout — per-user row order and visibility for the home page.

The dashboard grew to thirteen rows and the order was whatever I happened to
add things in. This lets the owner drag the rows they actually read to the top
and hide the ones they never open, and keeps that choice.

STORED SERVER-SIDE, PER USER, not in localStorage. The same account is read on
a phone and a Mac, and a layout that only exists in one browser is a layout you
have to redo on the other — plus it evaporates on a cache clear, which is
exactly the kind of small loss that makes a feature feel broken.

APPLIED WITH CSS `order`, NOT BY MOVING DOM NODES. The rows are literal HTML in
a 2,800-line template, and reordering them server-side would mean cutting the
page into thirteen includes. Flex `order` needs one style block, which the
template renders inline — so the saved layout is correct in the FIRST paint.
Reordering in JavaScript after load would show the default order and then jump,
on every single page view.

THE NORMALISE RULE THAT MATTERS: a saved layout is a PREFERENCE, never a
whitelist. Cards the user has never seen — anything added after they last saved
— are appended, not dropped. Get this backwards and shipping a new panel makes
it invisible to precisely the people who have used the feature, which is an
unfindable bug: the page looks fine and the new thing simply is not there.
"""
import paths
import atomic_io
import json
import os
import threading

STORE_FILE = paths.data("dashboard_layout.json")

# The rows, in the order a fresh account sees them. The id is a stable key that
# lives in the template as data-card and MUST NOT be renamed — a rename is
# indistinguishable from a deletion, so every saved layout would silently drop
# that row to the bottom.
CARDS = (
    ("ultimate", "👑 終極組合"),
    ("picks", "🏆 綜合前三名 買/賣"),
    ("watch", "👀 每日觀察清單"),
    ("vegas", "🌊 隧道翻多"),
    ("thrust", "⚡ 隧道上方爆量"),
    ("pulse", "⚡ Market Pulse"),
    ("breadth", "📊 Market Breadth"),
    ("entries", "🎯 Top Entry Candidates"),
    ("coins", "◈ Main Coins"),
    ("grip", "🧲 BTC 牽引力"),
    ("briefing", "📊 Today's Briefing"),
    ("radar", "🚀 Pump Radar"),
    ("flips", "🚀 壓力翻支撐"),
    ("zones", "📦 供需區進場"),
    ("czsc", "📐 中樞"),
    ("flow", "💧 資金流向"),
    ("sectors", "🧩 板塊"),
    ("oi", "🐋 OI 異常"),
    ("whale", "🐳 Whale Positioning"),
    ("liqmap", "💥 Liquidation Map"),
    ("news", "📰 Market Headlines"),
    ("signals", "📡 Signal Pulse"),
    ("hunting", "🎯 Hunting Signals"),
)

CARD_IDS = tuple(c[0] for c in CARDS)
CARD_TITLE = dict(CARDS)

# A card the owner asked to LEAD the board (👑, 2026-10-03). Missing from a
# saved order — it shipped after the save — it starts at the TOP rather than
# the bottom, where every other new card goes. Once someone moves it, their
# order has it and wins: the rule only ever fills an absence.
FEATURED = ("ultimate",)

# ── 專區 — the grouped navigator across the top of the dashboard ─────────────
# The board is one long scroll of sixteen panels; grouping them lets you jump
# to the one you came for. Short tab labels on purpose — the full title is on
# the panel itself, and a tab strip that wraps to three rows is the thing it
# was meant to replace.
#
# Derived from CARDS, not a second list: GROUPS names ids, and
# assert_groups_cover_every_card() fails the suite if a panel is added without
# a home or ends up in two. A navigator that silently omits a panel is worse
# than no navigator, because the panel is still there and now looks missing.
GROUPS = (
    ("幣種專區", (("oi", "OI 異常"), ("sectors", "板塊"), ("flow", "資金流向"),
                  ("whale", "巨鯨"), ("zones", "供需區"),
                  ("flips", "壓力翻支撐"), ("czsc", "中樞"),
                  ("coins", "主流幣"), ("liqmap", "清算地圖"))),
    ("訊號專區", (("ultimate", "終極組合"), ("picks", "綜合前三"), ("watch", "每日觀察"), ("vegas", "隧道翻多"),
                  ("thrust", "上方爆量"),
                  ("entries", "進場候選"),
                  ("signals", "訊號脈動"), ("hunting", "獵捕中"), ("radar", "動能雷達"))),
    ("行情專區", (("grip", "BTC 牽引力"), ("pulse", "市場脈動"),
                  ("breadth", "廣度"), ("briefing", "今日簡報"))),
    ("新聞專區", (("news", "即時新聞"),)),
)

# Destinations that are pages rather than dashboard panels. They sit in the
# same strip because "where do I find the US stocks" is the same question, and
# sending someone hunting through the sidebar for it is the failure this is
# fixing.
GROUP_LINKS = (
    ("美股專區", (("/us", "美股進場"), ("/tw", "台股進場"),
                  ("/stocks", "市場看板"), ("/universe", "3D 宇宙"))),
)


def assert_groups_cover_every_card() -> None:
    """Every panel has exactly one home. Raises with the offenders named."""
    seen = [cid for _, items in GROUPS for cid, _ in items]
    missing = [c for c in CARD_IDS if c not in seen]
    dupes = sorted({c for c in seen if seen.count(c) > 1})
    unknown = [c for c in seen if c not in CARD_IDS]
    if missing or dupes or unknown:
        raise AssertionError(
            f"dashboard groups are wrong — missing: {missing}, "
            f"duplicated: {dupes}, unknown ids: {unknown}")


assert_groups_cover_every_card()

_lock = threading.Lock()


def default_layout() -> dict:
    return {"order": list(CARD_IDS), "hidden": []}


def normalise(saved: dict) -> dict:
    """Turn anything that came off disk (or off the wire) into a usable layout.

    Four things go wrong here and all four are silent:
      · an id that no longer exists  → dropped (a removed panel)
      · a known id that is missing   → APPENDED (a panel added since the save)
      · the same id twice            → first wins
      · hidden listing everything    → allowed; an empty dashboard is a choice,
                                        and the edit bar is outside the rows
    """
    saved = saved if isinstance(saved, dict) else {}
    raw = saved.get("order")
    order, seen = [], set()
    for cid in raw if isinstance(raw, list) else []:
        if cid in CARD_TITLE and cid not in seen:
            order.append(cid)
            seen.add(cid)
    # Appended in their DEFAULT position relative to each other, so adding two
    # panels at once does not scramble them into save order. A FEATURED one
    # goes to the front instead — but only when the layout could not have had
    # it: saved before it existed. save() records the cards it knew (`known`),
    # so a layout saved since keeps a left-out featured card last, like any
    # other.
    known = saved.get("known")
    known = set(known) if isinstance(known, list) else None
    missing = [cid for cid in CARD_IDS if cid not in seen]
    front = [c for c in missing if c in FEATURED and (known is None or c not in known)]
    order = front + order + [c for c in missing if c not in front]
    raw_hidden = saved.get("hidden")
    hidden = [c for c in (raw_hidden if isinstance(raw_hidden, list) else [])
              if c in CARD_TITLE]
    return {"order": order, "hidden": sorted(set(hidden), key=CARD_IDS.index)}


# The site-wide layout an admin publishes for everyone who cannot edit one.
#
# Only admins may edit (owner's decision, 2026-08-14), which left non-admins
# permanently on the built-in order with no way to change it and no way to
# benefit from the owner's arrangement — the curation reached nobody. An admin
# save now also writes here, and anyone without a personal layout reads it.
#
# Safe as a reserved key because _key() derives from flask_login's get_id(),
# which is "<integer id>|<token>" — a numeric id can never collide with this.
# Pinned by test_the_site_default_key_cannot_collide_with_a_real_user.
DEFAULT_KEY = "__site_default__"


def _key(user_id) -> str:
    """The stable half of a user identity.

    flask_login's get_id() here returns "<id>|<session_token>", and that token
    is ROTATED — new_session_token() runs on a password change and on
    log-out-everywhere. Keyed on the whole string, changing your password would
    silently orphan your saved layout and the dashboard would quietly revert to
    default with nothing to explain it.

    Splitting on "|" also folds any row already written under the long form
    onto the right bucket, so this heals rather than abandoning them.
    """
    return str(user_id).split("|")[0]


def _read_all() -> dict:
    try:
        with open(STORE_FILE, encoding="utf-8") as f:
            raw = json.load(f) or {}
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    # Fold legacy "<id>|<token>" keys onto the stable id. Later keys win, which
    # for a rotated token means the most recently written layout survives.
    out = {}
    for k, v in raw.items():
        out[_key(k)] = v
    return out


def _write_all(allof: dict) -> None:
    tmp = atomic_io.tmp_path(STORE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(allof, f)
    os.replace(tmp, STORE_FILE)


def load(user_id) -> dict:
    """One user's layout: their own if they have one, else what the admin
    published, else the built-in order.

    The fallback is what makes admin-only editing coherent. Without it a
    non-admin could never see anything but CARDS order, no matter what the
    owner arranged.
    """
    allof = _read_all()
    mine = allof.get(_key(user_id))
    if mine:
        return normalise(mine)
    return normalise(allof.get(DEFAULT_KEY) or {})


def save(user_id, layout: dict, is_admin: bool = False) -> dict:
    """Persist and return what was actually stored (normalised).

    An admin save writes TWICE: to their own slot, and to the site default that
    everyone without a personal layout reads. Both, not just the shared one —
    an admin who later stops being one must not lose their arrangement, and
    keeping the personal copy means the two can diverge later without a
    migration.
    """
    # A save is made NOW, from an editor that lists every current card — so it
    # is never a layout that predates one, and nothing featured jumps on it.
    clean = normalise(dict(layout if isinstance(layout, dict) else {}, known=list(CARD_IDS)))
    stored = dict(clean, known=list(CARD_IDS))      # what existed at this save
    with _lock:
        allof = _read_all()
        allof[_key(user_id)] = stored
        if is_admin:
            allof[DEFAULT_KEY] = stored
        _write_all(allof)
    return clean


def reset(user_id, is_admin: bool = False) -> dict:
    """Back to the built-in order.

    For an admin this clears the published default too. Clearing only the
    personal copy would leave every other user still looking at the layout the
    admin just abandoned, with no control that removes it — "回預設" has to mean
    the same thing to the person pressing it as it does to everyone reading the
    page.
    """
    with _lock:
        allof = _read_all()
        allof.pop(_key(user_id), None)
        if is_admin:
            allof.pop(DEFAULT_KEY, None)
        _write_all(allof)
    return default_layout()


def style_block(layout: dict) -> str:
    """The inline CSS that puts the rows where the user wants them.

    Emitted into the template so the first paint is already correct. `order`
    is 1-based with the hidden rows still numbered — leaving gaps is harmless
    and keeps the number equal to the row's rank, which makes this readable in
    devtools when something looks wrong.
    """
    layout = normalise(layout)
    hidden = set(layout["hidden"])
    out = []
    for i, cid in enumerate(layout["order"], start=1):
        out.append(f'.page-wrap > [data-card="{cid}"]{{order:{i}}}')
        if cid in hidden:
            out.append(f'.page-wrap > [data-card="{cid}"]{{display:none}}')
    return "".join(out)


def cards_for_editor(layout: dict) -> list:
    """[{id, title, hidden}] in the user's own order — what the edit bar lists."""
    layout = normalise(layout)
    hidden = set(layout["hidden"])
    return [{"id": c, "title": CARD_TITLE[c], "hidden": c in hidden}
            for c in layout["order"]]
