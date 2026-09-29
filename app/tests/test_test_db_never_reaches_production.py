"""The suite's throwaway DB must never reach a production process.

2026-09-28: a restart spawned while the suite ran inherited WOLF_USERS_DB_URI
and WOLF_SIGNALS_DB_URI, restart_ctl handed its caller's environment to every
restart after it, and the live site ran on the test users DB — every real
account read as "no such user" and the owner could not log in for a day. The
signal writers went to the throwaway DB with it.

Three layers, each tested: app.py refuses the override outside pytest,
restart_ctl strips it from what a restart inherits, and both launchers unset it.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HERE)


def test_the_override_is_refused_outside_the_test_suite(monkeypatch, capsys):
    import app as A
    monkeypatch.setenv("WOLF_USERS_DB_URI", "sqlite:////tmp/leaked.db")
    assert A._test_db_override("WOLF_USERS_DB_URI") == "sqlite:////tmp/leaked.db"   # under pytest
    monkeypatch.delitem(sys.modules, "pytest")
    assert A._test_db_override("WOLF_USERS_DB_URI") is None, "production honoured the test DB"
    assert "ignored" in capsys.readouterr().out


def test_a_restart_does_not_inherit_the_test_db(monkeypatch):
    import restart_ctl
    monkeypatch.setenv("WOLF_USERS_DB_URI", "sqlite:////tmp/leaked.db")
    monkeypatch.setenv("WOLF_SIGNALS_DB_URI", "sqlite:////tmp/leaked-signals.db")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x.py::y (call)")
    env = restart_ctl._clean_env()
    for k in ("WOLF_USERS_DB_URI", "WOLF_SIGNALS_DB_URI", "PYTEST_CURRENT_TEST"):
        assert k not in env, f"a restart would carry {k} into production"


def test_both_launchers_unset_it_before_starting_anything():
    run_all = open(os.path.join(ROOT, "run_all.sh"), encoding="utf-8").read()
    assert run_all.index("unset WOLF_USERS_DB_URI WOLF_SIGNALS_DB_URI") < \
        run_all.index('detach -u app.py'), "run_all.sh launches before it unsets"
    restart = open(os.path.join(ROOT, "restart.sh"), encoding="utf-8").read()
    assert restart.index("unset WOLF_USERS_DB_URI WOLF_SIGNALS_DB_URI") < \
        restart.index("\n./run_all.sh bg"), "restart.sh hands them to run_all.sh"   # the call, not the header comment


def test_the_app_names_the_variables_it_guards():
    import app as A
    assert set(A.TEST_DB_ENV) == {"WOLF_USERS_DB_URI", "WOLF_SIGNALS_DB_URI"}


def test_no_test_can_start_a_real_restart(monkeypatch, tmp_path):
    """The origin of the leak: the suite called the real /restart. Under pytest
    request() refuses unless a test injects its own spawn."""
    import restart_ctl
    monkeypatch.setattr(restart_ctl, "STATE_FILE", str(tmp_path / "restart_state.json"), raising=False)
    ok, msg = restart_ctl.request("from a test")
    assert ok is False and "refused" in msg


def test_the_liveness_test_stubs_the_restart():
    src = open(os.path.join(HERE, "tests", "test_tg_command_liveness.py"), encoding="utf-8").read()
    assert 'monkeypatch.setattr(restart_ctl, "request"' in src


def test_every_detached_process_gets_its_own_session():
    """2026-09-29: nohup + disown did not survive the launcher tearing down its
    process group — the stack died with the shell that started it, and the
    auto-heal agent's 111 relaunches each died as the agent exited (~9.5h
    down). Every bg launch must go through detach(), which setsid()s."""
    run_all = open(os.path.join(ROOT, "run_all.sh"), encoding="utf-8").read()
    bg = run_all[run_all.index('if [ "$MODE" = "bg" ]'):]
    bg = bg[:bg.index("sleep 3")]
    assert "os.setsid()" in run_all
    assert "nohup \"$PYTHON\" -u" not in bg, "a bg launch bypasses detach()"
    for script in ("app.py", "strategy2_scanner.py", "strategy3_scanner.py", "bot.py"):
        assert f"detach -u {script}" in bg or script == "bot.py" and "detach -u bot.py" in bg


def test_the_autoheal_agent_does_not_kill_what_it_launched():
    plist = open(os.path.join(ROOT, "launchd", "com.wolfman.wolfscanner.autoheal.plist"),
                 encoding="utf-8").read()
    i = plist.index("<key>AbandonProcessGroup</key>")
    assert plist[i:i + 80].split("</key>")[1].strip().startswith("<true/>")
