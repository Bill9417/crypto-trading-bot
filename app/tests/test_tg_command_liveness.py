"""Every advertised Telegram command must actually run.

S4 was deleted on 2026-08-26 and three of its four modules went with it, but
`/s4` and `/s4unblock` stayed in the router AND in the help text, and "s4"
stayed in REFRESHABLE_CMDS so the reply still drew a 🔄 button. All of it
raised ModuleNotFoundError for nine days while being advertised as working.

Nothing caught it because the failure lives inside a LAZY import in a branch
no test exercised. The import is lazy on purpose — a top-level one would have
broken startup — which is precisely why it needs a test instead.

The checks are BEHAVIOURAL: they call the real router. A first version parsed
`cmd == "x"` out of the source and wrongly reported /guide as unrouted, because
that one dispatches through a tuple constant. How the dispatch is spelled is
not the thing being tested.
"""
import importlib
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tg_commands as T  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "tg_commands.py")
STDLIB = {"os", "sys", "re", "json", "time", "datetime", "math", "importlib",
          "traceback", "subprocess", "zoneinfo", "random", "statistics"}


def _source():
    with open(SRC, encoding="utf-8") as f:
        return f.read()


def _lazy_imports():
    """Modules imported INSIDE a function — the ones startup would not surface."""
    return sorted({m.group(1) for m in
                   re.finditer(r"^\s{4,}(?:import|from)\s+([a-z_][a-z0-9_]*)",
                               _source(), re.M)} - STDLIB)


def _advertised():
    """Commands the help text promises, e.g. '"/winrate — ...'."""
    out = sorted(set(re.findall(r'"/([a-z0-9]+)\s+—', _source())))
    assert out, "the help-text regex stopped matching — fix the test, not the code"
    return out


def _named_in_sets():
    """Command names sitting in OWNER_ONLY / REFRESHABLE_CMDS / GUIDE_CMDS."""
    out = set()
    for name in dir(T):
        v = getattr(T, name)
        if name.isupper() and isinstance(v, (set, frozenset, tuple)):
            out |= {x for x in v
                    if isinstance(x, str) and re.fullmatch(r"[a-z][a-z0-9]*", x)}
    return sorted(out)


@pytest.mark.parametrize("mod", _lazy_imports())
def test_every_lazily_imported_module_exists(mod):
    try:
        importlib.import_module(mod)
    except ModuleNotFoundError as exc:
        pytest.fail(f"a command imports {mod!r}, which does not exist: {exc}")
    except Exception:
        pass          # imports but needs config — not this test's business


@pytest.fixture(autouse=True)
def _no_real_restart(monkeypatch):
    """/restart is an owner command, so this file routes it — and until
    2026-09-28 that call reached the REAL restart_ctl.request and relaunched
    production from inside pytest on every standalone run. Routing is the
    thing under test; the restart itself never is."""
    import restart_ctl
    monkeypatch.setattr(restart_ctl, "request",
                        lambda reason="", **k: (False, f"stubbed restart ({reason})"))


def _routes(cmd):
    """(routed, note). A command may legitimately return an error string; what
    it may not do is fail to route, or die on a module that is gone."""
    try:
        return T.handle(cmd, "", owner=True) is not None, ""
    except ModuleNotFoundError as exc:
        return False, f"module gone: {exc}"
    except Exception:
        return True, ""     # it ran, then failed on config/network


@pytest.mark.parametrize("cmd", _advertised())
def test_every_advertised_command_actually_routes(cmd):
    ok, note = _routes(cmd)
    assert ok, f"/{cmd} is advertised but does not work. {note}"


@pytest.mark.parametrize("cmd", _named_in_sets())
def test_no_command_set_names_something_the_router_dropped(cmd):
    """A name in OWNER_ONLY or REFRESHABLE_CMDS that no longer routes is dead
    config reading as a live feature — REFRESHABLE_CMDS still listed "s4"
    after the module was deleted, so replies carried a 🔄 button for a command
    that could only crash."""
    ok, note = _routes(cmd)
    assert ok, f"{cmd!r} is named in a command set but does not route. {note}"


def test_the_deleted_s4_commands_are_gone():
    """The specific regression, pinned by name."""
    src = _source()
    for gone in ("strategy4_exec", "import strategy4\n"):
        assert gone not in src, f"{gone!r} still referenced after S4 was deleted"
