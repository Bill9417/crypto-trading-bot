"""🗂 Code in app/, live state in app/data/ — and only paths.py decides.

Owner, 2026-10-02: 「make my project have a perfect structure」. 76 state
files lived interleaved with 141 modules, each module writing beside its own
source. They moved to app/data/ (scripts/migrate_data_dir.py). What must hold:
  · no module builds a data path from its own folder — every one goes through
    paths.data(), or a module moved later relocates its record to an empty
    new file (the failure that wiped /receipts three times was a cousin);
  · once app/data/ holds the state, no state file reappears in app/ — one
    that does was written by a path this change missed, starting from empty;
  · paths.data() still finds a file that has not been moved yet, so the code
    is right before the migration, after it, and on another copy of the repo.
"""
import ast
import glob
import os

import paths

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _is_path_fn(func, name):
    # os.path.<name>, and any alias of os (`import os as _os` hid one read from
    # the first sweep): the attribute chain is what matters, not the spelling.
    return (isinstance(func, ast.Attribute) and func.attr == name
            and isinstance(func.value, ast.Attribute) and func.value.attr == "path")


def _is_dirname(node):
    # dirname(__file__), dirname(abspath(__file__)) — and dirname(SOME_STATE_FILE):
    # a sibling of another state file is still a path built beside something,
    # not one paths.py decided.
    return isinstance(node, ast.Call) and _is_path_fn(node.func, "dirname")


def test_no_module_builds_a_data_path_from_its_own_folder():
    bad = []
    for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
        if os.path.basename(path) == "paths.py":
            continue
        tree = ast.parse(open(path, encoding="utf-8").read())
        bases = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and _is_dirname(n.value)
                 for t in n.targets if isinstance(t, ast.Name)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _is_path_fn(node.func, "join") and len(node.args) == 2:
                a, b = node.args
                if (_is_dirname(a) or (isinstance(a, ast.Name) and a.id in bases)) and \
                        isinstance(b, ast.Constant) and str(b.value).endswith((".json", ".jsonl")) and \
                        "*" not in str(b.value):           # a glob for the unmigrated is not a path
                    bad.append(f"{os.path.basename(path)}:{node.lineno} {b.value}")
    assert not bad, f"data paths built beside the code (use paths.data): {bad}"


def test_once_migrated_no_state_file_reappears_beside_the_code():
    # The migration leaves this marker; before it ran there is nothing to guard.
    if not os.path.exists(os.path.join(paths.DATA_DIR, ".migrated")):
        return
    stray = sorted(os.path.basename(p) for p in glob.glob(os.path.join(APP, "*.json")) +
                   glob.glob(os.path.join(APP, "*.jsonl")))
    assert not stray, f"state written beside the code by a path that skips paths.data: {stray}"


def test_data_finds_an_unmoved_file_then_prefers_the_new_home(tmp_path, monkeypatch):
    app_dir, data_dir = tmp_path, tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(paths, "APP_DIR", str(app_dir))
    monkeypatch.setattr(paths, "DATA_DIR", str(data_dir))
    assert paths.data("x.json") == str(data_dir / "x.json")          # new file: the new home
    (app_dir / "x.json").write_text("{}")
    assert paths.data("x.json") == str(app_dir / "x.json")           # not moved yet: found
    (data_dir / "x.json").write_text("{}")
    assert paths.data("x.json") == str(data_dir / "x.json")          # moved: never the old one again


def test_the_backup_covers_the_data_folder_and_anything_not_moved_yet():
    src = open(os.path.join(APP, "backup_state.py"), encoding="utf-8").read()
    assert "paths.DATA_DIR" in src and 'os.path.join(APP_DIR, "*.json")' in src
