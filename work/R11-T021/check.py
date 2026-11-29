#!/usr/bin/env python3
"""Check `git cherry -v main` lists the unmerged commit on topic, and none on main."""

import json
import os
import pathlib
import subprocess
import tempfile


HERE = pathlib.Path(__file__).resolve().parent
AUTHOR_NAME = "Course Student"
AUTHOR_EMAIL = "student@example.invalid"
FIXED_DATE = "2001-01-01T00:00:00+00:00"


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
        "notes": read_if_exists(repo / "notes.txt"),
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
        "branch_at_B": "topic",
        "current_branch": "main at commit C",
        "operation": ["git", "cherry", "-v", "main"],
        "prediction": (
            "On topic, git cherry -v main lists commit B with a '+' sign, meaning "
            "its change is not in main. On main, the same command lists nothing. "
            "The command is read-only: HEAD, branches, index, and working tree "
            "are unchanged."
        ),
    }
    expected = {
        "on_topic_cherry_lists_B_with_plus": True,
        "on_main_cherry_lists_nothing": True,
        "explicit_head_form_from_main_lists_B": True,
        "cherry_is_read_only": True,
        "branch_refs_unchanged": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T021-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        repo.mkdir()
        env, commits = make_fixture(repo)
        expected_line = f"+ {commits['B']} B: add beta"

        # On topic: B is not in main, so cherry lists it with '+'.
        run(["git", "switch", "topic"], repo, env)
        before_topic = local_snapshot(repo, env)
        cherry_topic = run(["git", "cherry", "-v", "main"], repo, env, check=False)
        after_topic = local_snapshot(repo, env)

        # On main: every commit in main is in main, so cherry lists nothing.
        run(["git", "switch", "main"], repo, env)
        before_main = local_snapshot(repo, env)
        cherry_main = run(["git", "cherry", "-v", "main"], repo, env, check=False)
        # Explicit head form, run from main: same answer for topic.
        cherry_explicit = run(
            ["git", "cherry", "-v", "main", "topic"], repo, env, check=False
        )
        after_main = local_snapshot(repo, env)

        assert cherry_topic.returncode == 0, f"cherry on topic failed: {cherry_topic.stderr}"
        assert cherry_topic.stdout.strip() == expected_line, (
            f"cherry on topic listed {cherry_topic.stdout!r}, "
            f"expected exactly {expected_line!r}"
        )
        assert cherry_topic.stdout.strip().startswith("+ "), (
            "cherry on topic must mark B with '+', meaning not merged into main"
        )
        assert commits["B"] in cherry_topic.stdout, "cherry on topic must name commit B"
        assert "B: add beta" in cherry_topic.stdout, "cherry -v must show B's subject"
        assert cherry_topic.stdout.strip().count("\n") == 0, (
            "cherry on topic must list exactly one commit, not A or C"
        )
        assert cherry_main.returncode == 0, f"cherry on main failed: {cherry_main.stderr}"
        assert cherry_main.stdout == "", (
            f"cherry on main must list nothing, got {cherry_main.stdout!r}"
        )
        assert cherry_explicit.returncode == 0, (
            f"cherry -v main topic failed: {cherry_explicit.stderr}"
        )
        assert cherry_explicit.stdout.strip() == expected_line, (
            f"cherry -v main topic listed {cherry_explicit.stdout!r}, "
            f"expected exactly {expected_line!r}"
        )
        assert before_topic == after_topic, "git cherry must not change topic state"
        assert before_main == after_main, "git cherry must not change main state"
        assert before_topic["branch_refs"] == [
            f"refs/heads/main {commits['C']}", f"refs/heads/topic {commits['B']}"
        ]
        assert before_main["head"] == commits["C"]
        assert before_main["head_ref"] == "refs/heads/main"
        assert before_topic["head"] == commits["B"]
        assert before_topic["head_ref"] == "refs/heads/topic"
        assert before_topic["notes"] == "alpha\nbeta\n"
        assert before_topic["todo"] is None, "todo.txt is created by commit C on main, so it must not exist on topic"
        assert before_main["notes"] == "alpha\n"
        assert before_main["todo"] == "one\n"
        assert before_topic["status"] == "" and before_main["status"] == ""
        assert before_topic["staged_files"] == [] and before_main["staged_files"] == []

        actual = {
            "commit_ids": commits,
            "expected_cherry_line_on_topic": expected_line,
            "command": ["git", "cherry", "-v", "main"],
            "on_topic": {
                "branch": "topic",
                "command_returncode": cherry_topic.returncode,
                "command_stdout": cherry_topic.stdout,
                "command_stderr": cherry_topic.stderr,
            },
            "on_main": {
                "branch": "main",
                "command_returncode": cherry_main.returncode,
                "command_stdout": cherry_main.stdout,
                "command_stderr": cherry_main.stderr,
            },
            "explicit_head_from_main": {
                "command": ["git", "cherry", "-v", "main", "topic"],
                "command_returncode": cherry_explicit.returncode,
                "command_stdout": cherry_explicit.stdout,
                "command_stderr": cherry_explicit.stderr,
            },
            "snapshot_on_topic_before": before_topic,
            "snapshot_on_topic_after": after_topic,
            "snapshot_on_main_before": before_main,
            "snapshot_on_main_after": after_main,
            "assertions": {
                "on_topic_cherry_lists_B_with_plus": (
                    cherry_topic.returncode == 0
                    and cherry_topic.stdout.strip() == expected_line
                ),
                "on_main_cherry_lists_nothing": (
                    cherry_main.returncode == 0 and cherry_main.stdout == ""
                ),
                "explicit_head_form_from_main_lists_B": (
                    cherry_explicit.returncode == 0
                    and cherry_explicit.stdout.strip() == expected_line
                ),
                "cherry_is_read_only": (
                    before_topic == after_topic and before_main == after_main
                ),
                "branch_refs_unchanged": before_topic["branch_refs"] == [
                    f"refs/heads/main {commits['C']}",
                    f"refs/heads/topic {commits['B']}",
                ],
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
    print("PASS: on topic, git cherry -v main lists B with '+'; on main it lists nothing; cherry changed no state")


if __name__ == "__main__":
    main()
