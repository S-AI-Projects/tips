#!/usr/bin/env python3
"""Check that `git shortlog` groups commits by author and title, read-only."""

import json
import os
import pathlib
import subprocess
import tempfile


HERE = pathlib.Path(__file__).resolve().parent
AUTHOR_NAME = "Course Student"
AUTHOR_EMAIL = "student@example.invalid"
FIXED_DATE = "2001-01-01T00:00:00+00:00"


def run(args, cwd, env=None, check=True, stdin=None):
    """Run a subprocess; checked command failures raise CalledProcessError."""
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        stdin=stdin,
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


def local_snapshot(repo, env):
    return {
        "head": output(["git", "rev-parse", "HEAD"], repo, env),
        "head_ref": output(["git", "symbolic-ref", "HEAD"], repo, env),
        "branch_refs": refs(repo, env, "refs/heads/"),
        "index_tree": output(["git", "write-tree"], repo, env),
        "staged_files": output(
            ["git", "diff", "--cached", "--name-only"], repo, env
        ).splitlines(),
        "unstaged_files": output(["git", "diff", "--name-only"], repo, env).splitlines(),
        "status": output(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"], repo, env
        ),
        "notes": (repo / "notes.txt").read_text(encoding="utf-8"),
        "todo": (repo / "todo.txt").read_text(encoding="utf-8"),
    }


def make_fixture(repo):
    repo.mkdir()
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
    assert output(["git", "config", "--local", "--get", "user.name"], repo, env) == AUTHOR_NAME
    assert output(["git", "config", "--local", "--get", "user.email"], repo, env) == AUTHOR_EMAIL
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    return env, {"A": commit_a, "B": commit_b, "C": commit_c}


def main():
    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "topic appends beta\\n to notes.txt",
            "C": "main creates todo.txt containing one\\n",
        },
        "current_branch": "main at commit C",
        "topic_branch": "topic at commit B",
        "operation": ["git", "shortlog", "HEAD"],
        "operation_all": ["git", "shortlog", "--all"],
        "prediction": (
            "git shortlog HEAD groups the commits reachable from main under the "
            "single author Course Student: two subjects, A and C. B is on topic "
            "and is not reachable from main, so it is absent. git shortlog --all "
            "groups all three commits under the same author. The command is "
            "read-only: HEAD, branch refs, index, and working tree are unchanged."
        ),
    }
    expected = {
        "shortlog_head_groups": {"Course Student": ["A: add alpha", "C: add todo"]},
        "shortlog_head_excludes_B": True,
        "shortlog_all_groups": {
            "Course Student": ["A: add alpha", "B: add beta", "C: add todo"]
        },
        "shortlog_count_head": {"Course Student": 2},
        "bare_shortlog_reads_stdin": True,
        "refs_index_worktree_unchanged": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T022-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        env, commits = make_fixture(repo)

        before = local_snapshot(repo, env)

        shortlog_head = run(["git", "shortlog", "HEAD"], repo, env, check=False)
        shortlog_all = run(["git", "shortlog", "--all"], repo, env, check=False)
        shortlog_count = run(["git", "shortlog", "-s", "HEAD"], repo, env, check=False)
        # Bare `git shortlog` with no revision reads the log from stdin; with
        # empty stdin it prints nothing. Pass DEVNULL so it cannot block.
        bare_shortlog = run(
            ["git", "shortlog"],
            repo,
            env,
            check=False,
            stdin=subprocess.DEVNULL,
        )

        after = local_snapshot(repo, env)

        expected_head_stdout = (
            "Course Student (2):\n"
            "      A: add alpha\n"
            "      C: add todo\n"
            "\n"
        )
        expected_all_stdout = (
            "Course Student (3):\n"
            "      A: add alpha\n"
            "      B: add beta\n"
            "      C: add todo\n"
            "\n"
        )

        assert shortlog_head.returncode == 0, f"git shortlog HEAD failed: {shortlog_head.stderr}"
        assert shortlog_head.stdout == expected_head_stdout, (
            f"git shortlog HEAD output mismatch:\n{shortlog_head.stdout!r}"
        )
        assert "B: add beta" not in shortlog_head.stdout
        assert shortlog_all.returncode == 0, f"git shortlog --all failed: {shortlog_all.stderr}"
        assert shortlog_all.stdout == expected_all_stdout, (
            f"git shortlog --all output mismatch:\n{shortlog_all.stdout!r}"
        )
        assert shortlog_count.returncode == 0, f"git shortlog -s HEAD failed: {shortlog_count.stderr}"
        assert shortlog_count.stdout == "     2\tCourse Student\n", (
            f"git shortlog -s HEAD output mismatch: {shortlog_count.stdout!r}"
        )
        assert bare_shortlog.returncode == 0, f"bare git shortlog failed: {bare_shortlog.stderr}"
        assert bare_shortlog.stdout == "", (
            "bare git shortlog with empty stdin should print nothing: "
            f"{bare_shortlog.stdout!r}"
        )
        assert before == after, "git shortlog changed refs, index, or working tree"
        assert before["head"] == commits["C"]
        assert before["head_ref"] == "refs/heads/main"
        assert before["branch_refs"] == [
            f"refs/heads/main {commits['C']}", f"refs/heads/topic {commits['B']}"
        ]
        assert before["index_tree"] == after["index_tree"]
        assert before["staged_files"] == after["staged_files"] == []
        assert before["unstaged_files"] == after["unstaged_files"] == []
        assert before["status"] == after["status"] == ""
        assert before["notes"] == "alpha\n"
        assert before["todo"] == "one\n"

        actual = {
            "commit_ids": commits,
            "command": ["git", "shortlog", "HEAD"],
            "command_returncode": shortlog_head.returncode,
            "command_stdout": shortlog_head.stdout,
            "command_stderr": shortlog_head.stderr,
            "command_all": ["git", "shortlog", "--all"],
            "command_all_returncode": shortlog_all.returncode,
            "command_all_stdout": shortlog_all.stdout,
            "command_all_stderr": shortlog_all.stderr,
            "command_count": ["git", "shortlog", "-s", "HEAD"],
            "command_count_returncode": shortlog_count.returncode,
            "command_count_stdout": shortlog_count.stdout,
            "command_count_stderr": shortlog_count.stderr,
            "bare_command": ["git", "shortlog"],
            "bare_command_stdin": "empty (DEVNULL)",
            "bare_command_returncode": bare_shortlog.returncode,
            "bare_command_stdout": bare_shortlog.stdout,
            "bare_command_stderr": bare_shortlog.stderr,
            "local_before": before,
            "local_after": after,
            "changed_object": "none: git shortlog is read-only",
            "answer": (
                "git shortlog HEAD shows one author group, Course Student (2), "
                "with A and C; B is absent because it is only on topic. "
                "git shortlog --all shows the same author with all three "
                "subjects. HEAD, branch refs, index, and working tree are "
                "identical before and after."
            ),
            "assertions": {
                "fixture_refs_correct": (
                    before["head"] == commits["C"]
                    and before["head_ref"] == "refs/heads/main"
                    and before["branch_refs"]
                    == [
                        f"refs/heads/main {commits['C']}",
                        f"refs/heads/topic {commits['B']}",
                    ]
                ),
                "shortlog_head_groups_A_and_C_under_one_author": shortlog_head.stdout
                == expected_head_stdout,
                "shortlog_head_excludes_B": "B: add beta" not in shortlog_head.stdout,
                "shortlog_all_groups_A_B_and_C_under_one_author": shortlog_all.stdout
                == expected_all_stdout,
                "shortlog_count_head_is_2_for_the_author": shortlog_count.stdout
                == "     2\tCourse Student\n",
                "bare_shortlog_reads_stdin_and_prints_nothing_for_empty_stdin": (
                    bare_shortlog.returncode == 0 and bare_shortlog.stdout == ""
                ),
                "refs_index_and_worktree_unchanged": before == after,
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
    print("PASS: git shortlog groups A and C under one author from HEAD (3 with --all); refs, index, and worktree unchanged")


if __name__ == "__main__":
    main()
