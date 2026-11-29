#!/usr/bin/env python3
"""R11-T030 check: `git fetch -p` prunes a stale remote-tracking ref.

Fixture (standard A/B/C): temp repo, branch `main`, author
Course Student <student@example.invalid>, fixed dates
2001-01-01T00:00:00+00:00. Commit A creates notes.txt with "alpha\\n";
branch `topic` is created at B, which appends "beta\\n"; commit C on
`main` adds todo.txt with "one\\n". A second local bare repository is
the remote, reached over a file:// URL. Both `main` and `topic` are
pushed, then the remote `topic` branch is deleted from a *second*
clone (as another user would delete it): deleting it from this clone
with `git push origin :topic` would also delete this clone's own
`origin/topic` tracking ref, so no stale ref would be left to prune.
The check predicts, runs `git fetch -p`, and asserts the
stale ref is gone while the local `topic` branch, `main`, HEAD, index
and worktree are untouched. `git remote prune origin` is then run to
show it is the equivalent operation (a no-op once pruning is done).

Run from the repo root:  python3 work/R11-T030/check.py
Prints a PASS line and exits 0 on success; any failed assertion
exits non-zero (AssertionError).
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

AUTHOR_NAME = "Course Student"
AUTHOR_EMAIL = "student@example.invalid"
FIXED_DATE = "2001-01-01T00:00:00+00:00"

BASE_ENV = dict(
    os.environ,
    GIT_CONFIG_NOSYSTEM="1",
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_AUTHOR_NAME=AUTHOR_NAME,
    GIT_AUTHOR_EMAIL=AUTHOR_EMAIL,
    GIT_COMMITTER_NAME=AUTHOR_NAME,
    GIT_COMMITTER_EMAIL=AUTHOR_EMAIL,
    GIT_AUTHOR_DATE=FIXED_DATE,
    GIT_COMMITTER_DATE=FIXED_DATE,
)


def run(cmd, cwd, check=True):
    """Run a command, returning the CompletedProcess (text mode)."""
    return subprocess.run(
        cmd, cwd=cwd, env=BASE_ENV, text=True,
        capture_output=True, check=check,
    )


def ref_exists(repo, ref):
    """True if the fully-qualified ref exists (exit code only)."""
    proc = run(
        ["git", "show-ref", "--verify", "--quiet", ref],
        cwd=repo, check=False,
    )
    return proc.returncode == 0


def rev_parse(repo, rev):
    return run(["git", "rev-parse", rev], cwd=repo).stdout.strip()


def sanitize(obj, tmp):
    """Replace the real temp path with <temporary> in nested data."""
    if isinstance(obj, str):
        return obj.replace(tmp, "<temporary>")
    if isinstance(obj, dict):
        return {k: sanitize(v, tmp) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v, tmp) for v in obj]
    return obj


def main():
    with tempfile.TemporaryDirectory(prefix="r11-t030-") as td:
        tmp = td  # string form, for sanitising evidence output
        bare = Path(td) / "remote.git"
        repo = Path(td) / "repo"

        # --- Bare remote -------------------------------------------------
        run(["git", "init", "--bare", "-b", "main", str(bare)], cwd=td)

        # --- Work repo: A, topic at B, C on main ------------------------
        run(["git", "init", "-b", "main", str(repo)], cwd=td)
        run(["git", "config", "user.name", AUTHOR_NAME], cwd=repo)
        run(["git", "config", "user.email", AUTHOR_EMAIL], cwd=repo)

        (repo / "notes.txt").write_text("alpha\n")
        run(["git", "add", "notes.txt"], cwd=repo)
        run(["git", "commit", "-m", "A: alpha"], cwd=repo)
        commit_a = rev_parse(repo, "HEAD")

        run(["git", "switch", "-c", "topic"], cwd=repo)
        with open(repo / "notes.txt", "a") as f:
            f.write("beta\n")
        run(["git", "add", "notes.txt"], cwd=repo)
        run(["git", "commit", "-m", "B: beta"], cwd=repo)
        commit_b = rev_parse(repo, "HEAD")

        run(["git", "switch", "main"], cwd=repo)
        (repo / "todo.txt").write_text("one\n")
        run(["git", "add", "todo.txt"], cwd=repo)
        run(["git", "commit", "-m", "C: one"], cwd=repo)
        commit_c = rev_parse(repo, "HEAD")

        # --- Remote: push main + topic, then delete remote topic --------
        remote_url = bare.as_uri()  # file:// URL
        run(["git", "remote", "add", "origin", remote_url], cwd=repo)
        run(["git", "push", "origin", "main", "topic"], cwd=repo)
        run(["git", "fetch", "origin"], cwd=repo)

        # Precondition: the remote-tracking ref exists before deletion.
        assert ref_exists(repo, "refs/remotes/origin/topic"), (
            "precondition: refs/remotes/origin/topic should exist "
            "after pushing and fetching topic"
        )

        # Delete the branch on the remote side only, from a second
        # clone. Deleting it from this clone (`git push origin :topic`
        # here) would also delete this clone's own `origin/topic`
        # tracking ref, leaving no stale ref to prune — so the
        # deletion must happen elsewhere, as it would when another
        # user deletes the branch.
        other = Path(td) / "other"
        run(["git", "clone", "-q", remote_url, str(other)], cwd=td)
        run(["git", "config", "user.name", AUTHOR_NAME], cwd=other)
        run(["git", "config", "user.email", AUTHOR_EMAIL], cwd=other)
        deleted = run(["git", "push", "origin", ":topic"], cwd=other)
        assert deleted.returncode == 0, (
            f"git push origin :topic (from second clone) failed: "
            f"{deleted.stderr}"
        )

        # The remote no longer lists topic, but the local
        # remote-tracking ref is still there: it is now stale.
        ls_remote = run(["git", "ls-remote", "--heads", "origin"], cwd=repo)
        assert "refs/heads/topic" not in ls_remote.stdout, (
            "precondition: remote should no longer list topic after "
            f"deletion, got: {ls_remote.stdout}"
        )
        assert ref_exists(repo, "refs/remotes/origin/topic"), (
            "precondition: refs/remotes/origin/topic should still exist "
            "locally (stale) before pruning"
        )

        # --- Prediction --------------------------------------------------
        prediction = (
            "git fetch -p will delete the stale remote-tracking ref "
            "refs/remotes/origin/topic (the only object it changes) and "
            "leave the local topic branch at B (its notes.txt still "
            "alpha + beta), main at C, HEAD on main, and the "
            "index/worktree untouched (notes.txt on main is alpha only). "
            "git remote prune origin is the equivalent operation."
        )

        # --- Operation: git fetch -p -------------------------------------
        fetch = run(["git", "fetch", "-p"], cwd=repo, check=False)

        # --- Operation: the equivalent spelling (no-op after pruning) ---
        prune = run(["git", "remote", "prune", "origin"], cwd=repo, check=False)

        # --- Observed state ----------------------------------------------
        remote_refs = run(
            ["git", "for-each-ref", "--format=%(refname)",
             "refs/remotes/"],
            cwd=repo,
        ).stdout.split()
        actual = {
            "commits": {"A": commit_a, "B": commit_b, "C": commit_c},
            "fetch_prune": {
                "command": "git fetch -p",
                "returncode": fetch.returncode,
                "stdout": fetch.stdout,
                "stderr": fetch.stderr,
            },
            "remote_prune": {
                "command": "git remote prune origin",
                "returncode": prune.returncode,
                "stdout": prune.stdout,
                "stderr": prune.stderr,
            },
            "refs": {
                "refs/remotes/origin/topic": (
                    "present" if ref_exists(repo, "refs/remotes/origin/topic")
                    else "absent"
                ),
                "refs/remotes/origin/main": rev_parse(
                    repo, "refs/remotes/origin/main"),
                "refs/heads/topic": rev_parse(repo, "refs/heads/topic"),
                "refs/heads/main": rev_parse(repo, "refs/heads/main"),
                "remote_refs": remote_refs,
            },
            "HEAD": run(["git", "symbolic-ref", "HEAD"], cwd=repo).stdout.strip(),
            "status_porcelain": run(
                ["git", "status", "--porcelain"], cwd=repo).stdout,
            "files": {
                "notes.txt": (repo / "notes.txt").read_text(),
                "todo.txt": (repo / "todo.txt").read_text(),
                # The worktree is on main, so notes.txt here is "alpha\n"
                # only; the "beta" line lives on the local topic branch.
                "topic:notes.txt": run(
                    ["git", "show", "topic:notes.txt"], cwd=repo).stdout,
            },
        }

        expected = {
            "refs/remotes/origin/topic": "absent",
            "refs/remotes/origin/main": commit_c,
            "refs/heads/topic": commit_b,
            "refs/heads/main": commit_c,
            "HEAD": "refs/heads/main",
            "status_porcelain": "",
            "files": {"notes.txt": "alpha\n", "todo.txt": "one\n",
                      "topic:notes.txt": "alpha\nbeta\n"},
            "fetch_prune_returncode": 0,
            "remote_prune_returncode": 0,
        }

        # --- Assertions (each must fail the check if wrong) -------------
        assertions = {}

        assertions["fetch_prune_exits_0"] = fetch.returncode == 0
        assert assertions["fetch_prune_exits_0"], (
            f"git fetch -p exited {fetch.returncode}: {fetch.stderr}"
        )

        assertions["fetch_reports_deleted_origin_topic"] = (
            "deleted" in fetch.stderr and "origin/topic" in fetch.stderr
        )
        assert assertions["fetch_reports_deleted_origin_topic"], (
            "git fetch -p should report the deleted ref, got stderr: "
            f"{fetch.stderr!r}"
        )

        assertions["stale_remote_tracking_ref_is_gone"] = (
            actual["refs"]["refs/remotes/origin/topic"] == "absent"
        )
        assert assertions["stale_remote_tracking_ref_is_gone"], (
            "refs/remotes/origin/topic still exists after git fetch -p"
        )

        assertions["origin_main_still_points_at_C"] = (
            actual["refs"]["refs/remotes/origin/main"] == commit_c
        )
        assert assertions["origin_main_still_points_at_C"], (
            "refs/remotes/origin/main moved or vanished: "
            f"{actual['refs']['refs/remotes/origin/main']} != {commit_c}"
        )

        assertions["local_topic_branch_untouched_at_B"] = (
            actual["refs"]["refs/heads/topic"] == commit_b
            and actual["files"]["topic:notes.txt"] == "alpha\nbeta\n"
        )
        assert assertions["local_topic_branch_untouched_at_B"], (
            "local topic branch moved or its content changed: "
            f"{actual['refs']['refs/heads/topic']} != {commit_b} or "
            f"topic:notes.txt={actual['files']['topic:notes.txt']!r}"
        )

        assertions["main_HEAD_index_worktree_untouched"] = (
            actual["refs"]["refs/heads/main"] == commit_c
            and actual["HEAD"] == "refs/heads/main"
            and actual["status_porcelain"] == ""
            and actual["files"]["notes.txt"] == "alpha\n"
            and actual["files"]["todo.txt"] == "one\n"
        )
        assert assertions["main_HEAD_index_worktree_untouched"], (
            "main, HEAD, index or worktree changed: "
            f"main={actual['refs']['refs/heads/main']}, "
            f"HEAD={actual['HEAD']}, "
            f"status={actual['status_porcelain']!r}, "
            f"files={actual['files']}"
        )

        assertions["remote_prune_is_equivalent_noop"] = (
            prune.returncode == 0
            and actual["refs"]["refs/remotes/origin/topic"] == "absent"
            and actual["refs"]["refs/heads/topic"] == commit_b
        )
        assert assertions["remote_prune_is_equivalent_noop"], (
            "git remote prune origin should exit 0 and change nothing "
            f"further: rc={prune.returncode}, stderr={prune.stderr!r}"
        )

        actual["assertions"] = assertions

        # --- Evidence files (written by the check itself) ---------------
        inputs = {
            "fixture": {
                "author": f"{AUTHOR_NAME} <{AUTHOR_EMAIL}>",
                "dates": FIXED_DATE,
                "branch": "main",
                "commits": {
                    "A": "notes.txt created with 'alpha\\n'",
                    "B": "branch topic created at B; notes.txt appends 'beta\\n'",
                    "C": "on main; todo.txt added with 'one\\n'",
                },
                "remote": "file://<temporary>/remote.git (local bare repository)",
                "setup": [
                    "git push origin main topic",
                    "from a second clone: git push origin :topic  "
                    "(deletes topic on the remote only; this clone's "
                    "origin/topic tracking ref goes stale)",
                ],
            },
            "operation": ["git fetch -p", "git remote prune origin"],
            "prediction": prediction,
        }
        (HERE / "inputs.json").write_text(
            json.dumps(sanitize(inputs, tmp), indent=2) + "\n")
        (HERE / "expected.json").write_text(
            json.dumps(sanitize(expected, tmp), indent=2) + "\n")
        (HERE / "actual.json").write_text(
            json.dumps(sanitize(actual, tmp), indent=2) + "\n")

        git_version = run(["git", "--version"], cwd=repo).stdout.strip()
        py_version = subprocess.run(
            ["python3", "--version"], env=BASE_ENV, text=True,
            capture_output=True, check=True,
        ).stdout.strip()
        (HERE / "versions.txt").write_text(f"{git_version}\n{py_version}\n")

    print("PASS: git fetch -p pruned refs/remotes/origin/topic; "
          "local topic (B), main (C), HEAD, index and worktree untouched; "
          "git remote prune origin is the equivalent no-op.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
