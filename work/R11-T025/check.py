#!/usr/bin/env python3
"""Check `git bisect` finds B as the first bad commit, and that paths with
spaces need quoting and `--` where a name could be read as a revision."""

import json
import os
import pathlib
import subprocess
import tempfile


HERE = pathlib.Path(__file__).resolve().parent
AUTHOR_NAME = "Course Student"
AUTHOR_EMAIL = "student@example.invalid"
FIXED_DATE = "2001-01-01T00:00:00+00:00"

TEST_SCRIPT = """#!/bin/sh
# Good = notes.txt has no "beta"; bad = "beta" is present (introduced by B).
if grep -q beta notes.txt; then exit 1; else exit 0; fi
"""


def run(args, cwd, env=None, check=True):
    """Run a subprocess; checked command failures raise CalledProcessError."""
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
    )


def output(args, cwd, env):
    return run(args, cwd, env).stdout.strip()


def refs(repo, env, namespace):
    return output(
        ["git", "for-each-ref", "--format=%(refname) %(objectname)", namespace],
        repo,
        env,
    ).splitlines()


def read_if_exists(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def local_snapshot(repo, env):
    head_ref = run(["git", "symbolic-ref", "-q", "HEAD"], repo, env, check=False)
    return {
        "head": output(["git", "rev-parse", "HEAD"], repo, env),
        # None on a detached HEAD (e.g. checked out at A for the quoting
        # assertions); a branch name otherwise.
        "head_ref": head_ref.stdout.strip() if head_ref.returncode == 0 else None,
        "branch_refs": refs(repo, env, "refs/heads/"),
        "index_tree": output(["git", "write-tree"], repo, env),
        "staged_files": output(
            ["git", "diff", "--cached", "--name-only"], repo, env
        ).splitlines(),
        "unstaged_files": output(["git", "diff", "--name-only"], repo, env).splitlines(),
        "status": output(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"], repo, env
        ),
        "notes": read_if_exists(repo / "notes.txt"),
        "release_notes": read_if_exists(repo / "release notes.txt"),
        "sample_one": read_if_exists(repo / "sample data" / "one.txt"),
        "todo": read_if_exists(repo / "todo.txt"),
    }


def make_fixture(repo):
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": AUTHOR_NAME,
            "GIT_AUTHOR_EMAIL": AUTHOR_EMAIL,
            "GIT_COMMITTER_NAME": AUTHOR_NAME,
            "GIT_COMMITTER_EMAIL": AUTHOR_EMAIL,
            "GIT_AUTHOR_DATE": FIXED_DATE,
            "GIT_COMMITTER_DATE": FIXED_DATE,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
    )

    run(["git", "init", "-b", "main"], repo, env)
    run(["git", "config", "--local", "user.name", AUTHOR_NAME], repo, env)
    run(["git", "config", "--local", "user.email", AUTHOR_EMAIL], repo, env)

    # A: notes.txt with "alpha".
    (repo / "notes.txt").write_text("alpha\n", encoding="utf-8")
    run(["git", "add", "notes.txt"], repo, env)
    run(["git", "commit", "-m", "A: add alpha"], repo, env)
    commit_a = output(["git", "rev-parse", "HEAD"], repo, env)

    # B: append "beta" AND add the spaced paths "release notes.txt" and
    # "sample data/one.txt". Linear main: bisect needs bad and good on one
    # line of history, so B stays on main and topic is branched at B.
    with (repo / "notes.txt").open("a", encoding="utf-8") as notes:
        notes.write("beta\n")
    (repo / "release notes.txt").write_text("release notes\n", encoding="utf-8")
    (repo / "sample data").mkdir()
    (repo / "sample data" / "one.txt").write_text("sample\n", encoding="utf-8")
    run(["git", "add", "notes.txt", "release notes.txt", "sample data"], repo, env)
    run(["git", "commit", "-m", "B: add beta"], repo, env)
    commit_b = output(["git", "rev-parse", "HEAD"], repo, env)
    run(["git", "branch", "topic"], repo, env)

    # C: todo.txt with "one", on main.
    (repo / "todo.txt").write_text("one\n", encoding="utf-8")
    run(["git", "add", "todo.txt"], repo, env)
    run(["git", "commit", "-m", "C: add todo"], repo, env)
    commit_c = output(["git", "rev-parse", "HEAD"], repo, env)

    assert output(["git", "rev-parse", "--show-toplevel"], repo, env) == str(repo.resolve())
    assert output(["git", "branch", "--show-current"], repo, env) == "main"
    assert output(["git", "rev-parse", "main"], repo, env) == commit_c
    assert output(["git", "rev-parse", "topic"], repo, env) == commit_b
    assert output(["git", "rev-parse", "HEAD^"], repo, env) == commit_b
    assert output(["git", "rev-parse", "HEAD~2"], repo, env) == commit_a
    assert output(["git", "config", "--local", "--get", "user.name"], repo, env) == AUTHOR_NAME
    assert output(["git", "config", "--local", "--get", "user.email"], repo, env) == AUTHOR_EMAIL
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    return env, {"A": commit_a, "B": commit_b, "C": commit_c}


def main():
    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "main appends beta\\n to notes.txt and adds "
            '"release notes.txt" and "sample data/one.txt"',
            "C": "main creates todo.txt containing one\\n",
        },
        "branch_at_B": "topic",
        "current_branch": "main at commit C",
        "fixture_shape": (
            "LINEAR main A -> B -> C with topic branched at B. The divergent "
            "fixture (B on topic, C on main from A) cannot work for bisect: "
            "B is not an ancestor of C, so bisect bad=C good=A could never "
            "return B. All file contents are identical to the standard fixture."
        ),
        "operation": [
            ["git", "bisect", "start"],
            ["git", "bisect", "bad"],
            ["git", "bisect", "good", "<A>"],
            ["git", "bisect", "run", "./test-bisect.sh"],
            ["git", "bisect", "reset"],
        ],
        "bisect_test_script": TEST_SCRIPT,
        "quoting_operations": [
            ["git", "log", "--oneline", "--all", "release notes.txt"],
            ["git", "log", "--oneline", "--all", "--", "release notes.txt"],
            ["git", "log", "--oneline", "--all", "sample data"],
            ["git", "log", "--oneline", "--all", "--", "sample data"],
            ["git", "log", "--oneline", "--all", "--", "release", "notes.txt"],
        ],
        "prediction": (
            "git bisect run identifies B as the first bad commit (exit 0). "
            "At A, where the spaced files do not exist yet, git log without "
            "-- fails with exit 128 (ambiguous argument); with -- it lists "
            "only B. At C, the unquoted shell-split form lists A and B, while "
            "the quoted form lists only B."
        ),
    }
    expected = {
        "bisect_run_identifies_B_as_first_bad_commit": True,
        "bisect_run_exit_code": 0,
        "bisect_reset_restores_main_at_C_clean": True,
        "quoting_without_dashdash_fails_128": True,
        "quoting_with_dashdash_lists_only_B": True,
        "unquoted_split_form_at_C_lists_A_and_B": True,
        "quoted_form_at_C_lists_only_B": True,
        "branch_refs": "main at C, topic at B",
    }

    with tempfile.TemporaryDirectory(prefix="R11-T025-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        repo.mkdir()
        env, commits = make_fixture(repo)
        expected_b_line = f"{commits['B'][:7]} B: add beta"
        expected_a_line = f"{commits['A'][:7]} A: add alpha"
        first_bad_line = f"{commits['B']} is the first bad commit"

        # B is the first commit containing the spaced paths; A contains neither.
        tree_b = output(
            ["git", "ls-tree", "-r", "--name-only", commits["B"]], repo, env
        ).splitlines()
        tree_a = output(
            ["git", "ls-tree", "-r", "--name-only", commits["A"]], repo, env
        ).splitlines()
        assert "release notes.txt" in tree_b, "B must add release notes.txt"
        assert "sample data/one.txt" in tree_b, "B must add sample data/one.txt"
        assert "release notes.txt" not in tree_a, "A must not contain release notes.txt"
        assert "sample data/one.txt" not in tree_a, "A must not contain sample data/one.txt"

        # --- Bisect: bad = C (HEAD), good = A. ---
        before_bisect = local_snapshot(repo, env)
        script = root / "test-bisect.sh"
        script.write_text(TEST_SCRIPT, encoding="utf-8")
        script.chmod(0o755)

        run(["git", "bisect", "start"], repo, env)
        run(["git", "bisect", "bad"], repo, env)
        run(["git", "bisect", "good", commits["A"]], repo, env)
        # With bad=C and good=A on a linear history, the midpoint is B.
        assert output(["git", "rev-parse", "HEAD"], repo, env) == commits["B"], (
            "bisect must check out B, the midpoint between good A and bad C"
        )
        bisect_run = run(
            ["git", "bisect", "run", str(script)], repo, env, check=False
        )
        bisect_output = bisect_run.stdout + bisect_run.stderr
        run(["git", "bisect", "reset"], repo, env)
        after_reset = local_snapshot(repo, env)

        assert bisect_run.returncode == 0, (
            f"git bisect run failed with exit {bisect_run.returncode}: {bisect_output}"
        )
        assert first_bad_line in bisect_output, (
            f"bisect run must print {first_bad_line!r}, got {bisect_output!r}"
        )
        assert after_reset == before_bisect, (
            "git bisect reset must restore the pre-bisect state exactly"
        )
        assert after_reset["head"] == commits["C"]
        assert after_reset["head_ref"] == "refs/heads/main"
        assert after_reset["status"] == ""
        assert not (repo / ".git" / "BISECT_START").exists(), (
            "BISECT_START must be gone after git bisect reset"
        )
        assert after_reset["branch_refs"] == [
            f"refs/heads/main {commits['C']}", f"refs/heads/topic {commits['B']}"
        ]

        # --- Quoting: at A the spaced files do not exist yet. ---
        run(["git", "checkout", commits["A"]], repo, env)
        snap_a = local_snapshot(repo, env)
        assert snap_a["release_notes"] is None, "release notes.txt must not exist at A"
        assert snap_a["sample_one"] is None, "sample data/one.txt must not exist at A"

        log_no_dd_release = run(
            ["git", "log", "--oneline", "--all", "release notes.txt"],
            repo, env, check=False,
        )
        log_dd_release = run(
            ["git", "log", "--oneline", "--all", "--", "release notes.txt"],
            repo, env, check=False,
        )
        log_no_dd_sample = run(
            ["git", "log", "--oneline", "--all", "sample data"],
            repo, env, check=False,
        )
        log_dd_sample = run(
            ["git", "log", "--oneline", "--all", "--", "sample data"],
            repo, env, check=False,
        )

        assert log_no_dd_release.returncode == 128, (
            "log without -- for 'release notes.txt' at A must fail with 128, "
            f"got {log_no_dd_release.returncode}: {log_no_dd_release.stdout!r} "
            f"{log_no_dd_release.stderr!r}"
        )
        assert "ambiguous argument" in log_no_dd_release.stderr, (
            "log without -- must report an ambiguous argument, got "
            f"{log_no_dd_release.stderr!r}"
        )
        assert log_dd_release.returncode == 0, (
            f"log with -- for 'release notes.txt' failed: {log_dd_release.stderr}"
        )
        assert log_dd_release.stdout.strip() == expected_b_line, (
            f"log with -- for 'release notes.txt' must list only B, got "
            f"{log_dd_release.stdout!r}"
        )
        assert log_no_dd_sample.returncode == 128, (
            "log without -- for 'sample data' at A must fail with 128, "
            f"got {log_no_dd_sample.returncode}: {log_no_dd_sample.stdout!r} "
            f"{log_no_dd_sample.stderr!r}"
        )
        assert "ambiguous argument" in log_no_dd_sample.stderr, (
            "log without -- must report an ambiguous argument, got "
            f"{log_no_dd_sample.stderr!r}"
        )
        assert log_dd_sample.returncode == 0, (
            f"log with -- for 'sample data' failed: {log_dd_sample.stderr}"
        )
        assert log_dd_sample.stdout.strip() == expected_b_line, (
            f"log with -- for 'sample data' must list only B, got "
            f"{log_dd_sample.stdout!r}"
        )

        # --- Quoting: at C, unquoted shell-split form vs quoted form. ---
        run(["git", "switch", "main"], repo, env)
        log_split = run(
            ["git", "log", "--oneline", "--all", "--", "release", "notes.txt"],
            repo, env, check=False,
        )
        log_quoted_c = run(
            ["git", "log", "--oneline", "--all", "--", "release notes.txt"],
            repo, env, check=False,
        )
        log_sample_c = run(
            ["git", "log", "--oneline", "--all", "--", "sample data"],
            repo, env, check=False,
        )
        final_snap = local_snapshot(repo, env)

        assert log_split.returncode == 0, f"split-form log failed: {log_split.stderr}"
        assert log_split.stdout.strip().splitlines() == [
            expected_b_line, expected_a_line
        ], (
            "unquoted shell-split '-- release notes.txt' matches two paths "
            f"(release, notes.txt) and must list B and A, got {log_split.stdout!r}"
        )
        assert log_quoted_c.returncode == 0, (
            f"quoted log at C failed: {log_quoted_c.stderr}"
        )
        assert log_quoted_c.stdout.strip() == expected_b_line, (
            f"quoted log at C must list only B, got {log_quoted_c.stdout!r}"
        )
        assert log_sample_c.returncode == 0, (
            f"sample-data log at C failed: {log_sample_c.stderr}"
        )
        assert log_sample_c.stdout.strip() == expected_b_line, (
            f"sample-data log at C must list only B, got {log_sample_c.stdout!r}"
        )
        assert final_snap["head"] == commits["C"]
        assert final_snap["head_ref"] == "refs/heads/main"
        assert final_snap["status"] == ""
        assert final_snap["notes"] == "alpha\nbeta\n"
        assert final_snap["release_notes"] == "release notes\n"
        assert final_snap["sample_one"] == "sample\n"
        assert final_snap["todo"] == "one\n"

        actual = {
            "commit_ids": commits,
            "expected_b_log_line": expected_b_line,
            "expected_a_log_line": expected_a_line,
            "expected_first_bad_line": first_bad_line,
            "bisect": {
                "test_script": TEST_SCRIPT,
                "midpoint_checked_out_was_B": True,
                "run_returncode": bisect_run.returncode,
                "run_stdout": bisect_run.stdout,
                "run_stderr": bisect_run.stderr,
                "snapshot_before_bisect": before_bisect,
                "snapshot_after_reset": after_reset,
                "bisect_start_removed_after_reset": not (
                    repo / ".git" / "BISECT_START"
                ).exists(),
            },
            "quoting_at_A": {
                "release_notes_without_dashdash": {
                    "command": ["git", "log", "--oneline", "--all", "release notes.txt"],
                    "command_returncode": log_no_dd_release.returncode,
                    "command_stdout": log_no_dd_release.stdout,
                    "command_stderr": log_no_dd_release.stderr,
                },
                "release_notes_with_dashdash": {
                    "command": ["git", "log", "--oneline", "--all", "--", "release notes.txt"],
                    "command_returncode": log_dd_release.returncode,
                    "command_stdout": log_dd_release.stdout,
                    "command_stderr": log_dd_release.stderr,
                },
                "sample_data_without_dashdash": {
                    "command": ["git", "log", "--oneline", "--all", "sample data"],
                    "command_returncode": log_no_dd_sample.returncode,
                    "command_stdout": log_no_dd_sample.stdout,
                    "command_stderr": log_no_dd_sample.stderr,
                },
                "sample_data_with_dashdash": {
                    "command": ["git", "log", "--oneline", "--all", "--", "sample data"],
                    "command_returncode": log_dd_sample.returncode,
                    "command_stdout": log_dd_sample.stdout,
                    "command_stderr": log_dd_sample.stderr,
                },
            },
            "quoting_at_C": {
                "unquoted_split_form": {
                    "command": ["git", "log", "--oneline", "--all", "--", "release", "notes.txt"],
                    "command_returncode": log_split.returncode,
                    "command_stdout": log_split.stdout,
                    "command_stderr": log_split.stderr,
                },
                "quoted_form": {
                    "command": ["git", "log", "--oneline", "--all", "--", "release notes.txt"],
                    "command_returncode": log_quoted_c.returncode,
                    "command_stdout": log_quoted_c.stdout,
                    "command_stderr": log_quoted_c.stderr,
                },
                "sample_data_quoted": {
                    "command": ["git", "log", "--oneline", "--all", "--", "sample data"],
                    "command_returncode": log_sample_c.returncode,
                    "command_stdout": log_sample_c.stdout,
                    "command_stderr": log_sample_c.stderr,
                },
            },
            "final_snapshot_on_main": final_snap,
            "assertions": {
                "bisect_run_identifies_B_as_first_bad_commit": (
                    bisect_run.returncode == 0 and first_bad_line in bisect_output
                ),
                "bisect_run_exit_code": bisect_run.returncode,
                "bisect_reset_restores_main_at_C_clean": (
                    after_reset == before_bisect
                    and after_reset["head"] == commits["C"]
                    and after_reset["status"] == ""
                ),
                "quoting_without_dashdash_fails_128": (
                    log_no_dd_release.returncode == 128
                    and "ambiguous argument" in log_no_dd_release.stderr
                    and log_no_dd_sample.returncode == 128
                    and "ambiguous argument" in log_no_dd_sample.stderr
                ),
                "quoting_with_dashdash_lists_only_B": (
                    log_dd_release.returncode == 0
                    and log_dd_release.stdout.strip() == expected_b_line
                    and log_dd_sample.returncode == 0
                    and log_dd_sample.stdout.strip() == expected_b_line
                ),
                "unquoted_split_form_at_C_lists_A_and_B": (
                    log_split.returncode == 0
                    and log_split.stdout.strip().splitlines()
                    == [expected_b_line, expected_a_line]
                ),
                "quoted_form_at_C_lists_only_B": (
                    log_quoted_c.returncode == 0
                    and log_quoted_c.stdout.strip() == expected_b_line
                    and log_sample_c.returncode == 0
                    and log_sample_c.stdout.strip() == expected_b_line
                ),
                "branch_refs": (
                    after_reset["branch_refs"]
                    == [
                        f"refs/heads/main {commits['C']}",
                        f"refs/heads/topic {commits['B']}",
                    ]
                ),
            },
        }

        # Sanitize the real temp path out of the evidence before writing it.
        actual_text = json.dumps(actual, indent=2)
        actual_text = actual_text.replace(str(root), "file://<temporary>")
        (HERE / "inputs.json").write_text(
            json.dumps(inputs, indent=2) + "\n", encoding="utf-8"
        )
        (HERE / "expected.json").write_text(
            json.dumps(expected, indent=2) + "\n", encoding="utf-8"
        )
        (HERE / "actual.json").write_text(actual_text + "\n", encoding="utf-8")
        versions = "\n".join(
            [
                run(["git", "--version"], HERE).stdout.strip(),
                run(["python3", "--version"], HERE).stdout.strip(),
            ]
        ) + "\n"
        (HERE / "versions.txt").write_text(versions, encoding="utf-8")
    print(
        "PASS: git bisect run identifies B as the first bad commit; "
        "quoting without '--' fails 128 at A, with '--' lists only B; "
        "unquoted split form at C lists A and B, quoted lists only B"
    )


if __name__ == "__main__":
    main()
