"""
Mark every account whose password is guessable as "must change" — now, not
at its next sign-in.

    python labs/flag_weak_accounts.py            # say which (masked)
    python labs/flag_weak_accounts.py --write    # flag them

WHY. The login route can only judge a password at sign-in, the one moment it
sees the plaintext. But a session here refreshes on every request, so an
account used daily never signs in again — and its guessable password would
stay forever. The hash audit (set_password.weak_reason) finds the same
accounts without the plaintext; flagging them sends each one to /password on
its very next page view. Nothing is changed for anyone: the owner of the
account picks the new password.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

import app as A  # noqa: E402
import login_guard  # noqa: E402
import set_password as SP  # noqa: E402


def main(write: bool) -> None:
    with A.app.app_context():
        for u in A.User.query.all():
            why = SP.weak_reason(u.username, u.password)
            if not why:
                continue
            role = "admin" if u.is_admin else "member"
            print(f"  {login_guard.mask(u.username):8} {role:6} — {why}")
            if write:
                login_guard.flag_weak(u.id, "username" if "username" in why else "common")
    print("flagged." if write else "(dry run — --write to flag)")


if __name__ == "__main__":
    main("--write" in sys.argv)
