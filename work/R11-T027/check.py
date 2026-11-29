#!/usr/bin/env python3
"""Check the failure diagnosis for `git log --oneline --graph --all --decorate`.

Bad case: the command is run OUTSIDE any repository. Git exits nonzero
(128 here) with a `fatal: not a git repository ...` diagnostic. The exact
wording of that diagnostic varies by Git version, so the check asserts
only the nonzero exit and the `fatal` category, never the byte-for-byte text.

Good case: the same command run inside the repository (or with
`git -C <repo>`) exits 0 and prints the oneline graph for all three
commits, with `main` and `topic` shown by `--decorate`.
"""

import json
import os
import pathlib
import subprocess
import tempfile


HERE = pathlib.Path(__file__).resolve().parent
AUTHOR_NAME = "Course Student"
AUTHOR_EMAIL = "student@example.invalid"
FIXED_DATE = "2001-01-01T00:00:00+00:00"
LOG_CMD = ["git", "log", "--oneline", "--graph", "--all", "--decorate"]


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


def make_fixture(repo, outside):
    repo.mkdir()
    outside.mkdir()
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

    (repo / "notes.txt").write_text("alpha\n", encoding="utf-8")
    run(["git", "add", "notes.txt"], repo, env)
    run(["git", "commit", "-m", "A: add alpha"], repo, env)
    commit_a = output(["git", "rev-parse", "HEAD"], repo, env)

    run(["git", "switch", "-c", "topic"], repo, env)
    with (repo / "notes.txt").open("a", encoding="utf-8") as notes:
        notes.write("beta\n")
    run(["git", "add", "notes.txt"], repo, env)
    run(["git", "commit", "-m", "B: add beta"], repo, env)
    commit_b = output(["git", "rev-parse", "HEAD"], repo, env)

    run(["git", "switch", "main"], repo, env)
    (repo / "todo.txt").write_text("one\n", encoding="utf-8")
    run(["git", "add", "todo.txt"], repo, env)
    run(["git", "commit", "-m", "C: add todo"], repo, env)
    commit_c = output(["git", "rev-parse", "HEAD"], repo, env)

    assert output(["git", "rev-parse", "--show-toplevel"], repo, env) == str(repo.resolve())
    assert output(["git", "branch", "--show-current"], repo, env) == "main"
    assert output(["git", "rev-parse", "main"], repo, env) == commit_c
    assert output(["git", "rev-parse", "topic"], repo, env) == commit_b
    assert output(["git", "rev-parse", "HEAD^"], repo, env) == commit_a
    assert output(["git", "rev-parse", "topic^"], repo, env) == commit_a
    assert (repo / "notes.txt").read_text(encoding="utf-8") == "alpha\n"
    assert (repo / "todo.txt").read_text(encoding="utf-8") == "one\n"
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    assert not (outside / ".git").exists()
    return env, {"A": commit_a, "B": commit_b, "C": commit_c}


def short_id(repo, env, commit):
    return output(["git", "rev-parse", "--short", commit], repo, env)


def main():
    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "topic appends beta\\n to notes.txt",
            "C": "main creates todo.txt containing one\\n",
        },
        "current_branch": "main at commit C",
        "bad_case": {
            "triggering_state": "current directory is a plain directory outside any repository",
            "operation": LOG_CMD,
            "prediction": "Git exits nonzero with a fatal diagnostic (exact wording varies by Git version).",
        },
        "corrected_case": {
            "operation": LOG_CMD,
            "run_inside": "the repository working tree",
            "alternative": ["git", "-C", "<repo>", *LOG_CMD[1:]],
            "prediction": "Exit 0; one graph line per commit (A, B, C) with short hashes and subjects, and --decorate shows (HEAD -> main) and (topic).",
        },
    }
    expected = {
        "bad_case_returncode_nonzero": True,
        "bad_case_stderr_contains_fatal": True,
        "corrected_case_returncode_zero": True,
        "corrected_case_lists_all_three_commits": True,
        "corrected_case_decorates_main_and_topic": True,
        "git_dash_C_correction_also_succeeds": True,
        "fixture_refs_and_worktree_unchanged_by_log": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T027-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        outside = root / "outside"
        env, commits = make_fixture(repo, outside)
        shorts = {key: short_id(repo, env, oid) for key, oid in commits.items()}

        before_head = output(["git", "rev-parse", "HEAD"], repo, env)
        before_status = output(["git", "status", "--porcelain=v1"], repo, env)

        # Bad case: run the log command outside any repository.
        bad = run(LOG_CMD, outside, env, check=False)

        # Corrected case: run the same command inside the repository.
        good = run(LOG_CMD, repo, env, check=False)

        # Smallest correction without changing directory: git -C <repo>.
        corrected = run(
            ["git", "-C", str(repo), *LOG_CMD[1:]], outside, env, check=False
        )

        after_head = output(["git", "rev-parse", "HEAD"], repo, env)
        after_status = output(["git", "status", "--porcelain=v1"], repo, env)
        after_main = output(["git", "rev-parse", "main"], repo, env)
        after_topic = output(["git", "rev-parse", "topic"], repo, env)

        subjects = ["A: add alpha", "B: add beta", "C: add todo"]

        # --- Assertions: bad case -------------------------------------------
        assert bad.returncode != 0, (
            f"Log outside a repo should fail, but exited {bad.returncode}: {bad.stdout!r} {bad.stderr!r}"
        )
        assert "fatal" in bad.stderr, (
            "Log outside a repo should print a fatal diagnostic, got: "
            f"{bad.stderr!r}"
        )
        assert "not a git repository" in bad.stderr, (
            "Log outside a repo should say it is not a git repository, got: "
            f"{bad.stderr!r}"
        )

        # --- Assertions: corrected case (inside the repo) -------------------
        assert good.returncode == 0, (
            f"Log inside the repo should succeed, but exited {good.returncode}: {good.stderr!r}"
        )
        for subject in subjects:
            assert subject in good.stdout, (
                f"Log output should list {subject!r}, got: {good.stdout!r}"
            )
        for key, short in shorts.items():
            assert short in good.stdout, (
                f"Log output should contain short hash {short} for commit {key}, got: {good.stdout!r}"
            )
        assert "main" in good.stdout and "topic" in good.stdout, (
            "--decorate should show main and topic, got: " f"{good.stdout!r}"
        )
        subject_lines = [
            line for line in good.stdout.splitlines() if any(s in line for s in subjects)
        ]
        assert len(subject_lines) == 3, (
            f"Log should print exactly one line per commit, got {len(subject_lines)} subject lines: {good.stdout!r}"
        )
        assert all("*" in line for line in subject_lines), (
            f"Every commit line should carry a graph marker '*', got: {good.stdout!r}"
        )

        # --- Assertions: git -C correction ----------------------------------
        assert corrected.returncode == 0, (
            f"git -C <repo> log should succeed, but exited {corrected.returncode}: {corrected.stderr!r}"
        )
        for subject in subjects:
            assert subject in corrected.stdout, (
                f"git -C log output should list {subject!r}, got: {corrected.stdout!r}"
            )

        # --- Assertions: log is read-only -----------------------------------
        assert after_head == before_head == commits["C"]
        assert after_main == commits["C"] and after_topic == commits["B"]
        assert before_status == after_status == ""
        assert (repo / "notes.txt").read_text(encoding="utf-8") == "alpha\n"
        assert (repo / "todo.txt").read_text(encoding="utf-8") == "one\n"

        def sanitize(text):
            return text.replace(str(root), "<temporary>")

        actual = {
            "commit_ids": commits,
            "short_ids": shorts,
            "bad_case": {
                "command": LOG_CMD,
                "cwd": "file://<temporary>/outside",
                "returncode": bad.returncode,
                "stdout": sanitize(bad.stdout),
                "stderr": sanitize(bad.stderr),
                "error_category": "fatal: not a git repository",
            },
            "corrected_case": {
                "command": LOG_CMD,
                "cwd": "file://<temporary>/repo",
                "returncode": good.returncode,
                "stdout": sanitize(good.stdout),
                "stderr": sanitize(good.stderr),
            },
            "git_dash_C_correction": {
                "command": ["git", "-C", "<repo>", *LOG_CMD[1:]],
                "cwd": "file://<temporary>/outside",
                "returncode": corrected.returncode,
                "stdout": sanitize(corrected.stdout),
                "stderr": sanitize(corrected.stderr),
            },
            "head_before": before_head,
            "head_after": after_head,
            "status_before": before_status,
            "status_after": after_status,
            "answer": (
                "Outside a repository the log command fails with a fatal "
                "diagnostic; inside the repository (or via git -C <repo>) it "
                "exits 0 and prints the oneline graph for A, B and C, "
                "decorated with (HEAD -> main) and (topic). Running log "
                "changes no refs, index or working-tree files."
            ),
            "assertions": {
                "bad_case_returncode_nonzero": bad.returncode != 0,
                "bad_case_stderr_contains_fatal": "fatal" in bad.stderr,
                "corrected_case_returncode_zero": good.returncode == 0,
                "corrected_case_lists_all_three_commits": all(
                    s in good.stdout for s in subjects
                ),
                "corrected_case_decorates_main_and_topic": (
                    "main" in good.stdout and "topic" in good.stdout
                ),
                "git_dash_C_correction_also_succeeds": (
                    corrected.returncode == 0
                    and all(s in corrected.stdout for s in subjects)
                ),
                "fixture_refs_and_worktree_unchanged_by_log": (
                    after_head == before_head
                    and after_main == commits["C"]
                    and after_topic == commits["B"]
                    and before_status == after_status == ""
                ),
            },
        }

    (HERE / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
    (HERE / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    (HERE / "actual.json").write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    versions = "\n".join(
        [
            run(["git", "--version"], HERE).stdout.strip(),
            run(["python3", "--version"], HERE).stdout.strip(),
        ]
    ) + "\n"
    (HERE / "versions.txt").write_text(versions, encoding="utf-8")
    print(
        "PASS: log outside a repo fails fatal (nonzero exit); "
        "inside the repo (or via git -C) it prints the oneline graph for A, B and C"
    )


if __name__ == "__main__":
    main()
