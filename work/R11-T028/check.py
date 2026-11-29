#!/usr/bin/env python3
"""Check which commits are unpushed: `git log --branches --not --remotes`.

Honest finding (verified against git 2.43.0): the three commands in this
guide do NOT agree out of the box. `git log --branches --not --remotes`
needs no upstream, so it lists topic's commit B at once. The two
alternatives, `git log @{u}..` and `git cherry -v`, both fail on `topic`
because `topic` has no upstream configured (exit 128 / 129). The fix is
`git branch --set-upstream-to=origin/main topic`; only after that do all
three commands agree that exactly B is unpushed. This check asserts the
failing case first, then the fix, then the agreement -- it asserts the
real behaviour, not the idealised one.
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


def bare_refs(remote, cwd, env, namespace):
    return output(
        ["git", f"--git-dir={remote}", "for-each-ref",
         "--format=%(refname) %(objectname)", namespace],
        cwd,
        env,
    ).splitlines()


def local_snapshot(repo, env):
    return {
        "head": output(["git", "rev-parse", "HEAD"], repo, env),
        "head_ref": output(["git", "symbolic-ref", "HEAD"], repo, env),
        "branch_refs": refs(repo, env, "refs/heads/"),
        "remote_tracking_refs": refs(repo, env, "refs/remotes/"),
        "index_tree": output(["git", "write-tree"], repo, env),
        "staged_files": output(
            ["git", "diff", "--cached", "--name-only"], repo, env
        ).splitlines(),
        "unstaged_files": output(
            ["git", "diff", "--name-only"], repo, env
        ).splitlines(),
        "status": output(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"],
            repo,
            env,
        ),
        "notes": (repo / "notes.txt").read_text(encoding="utf-8"),
        # todo.txt only exists on main (commit C); on topic it is absent.
        "todo": (
            (repo / "todo.txt").read_text(encoding="utf-8")
            if (repo / "todo.txt").exists()
            else None
        ),
    }


def make_fixture(repo, remote):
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

    run(["git", "init", "--bare", "--initial-branch=main", str(remote)], repo.parent, env)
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

    run(["git", "remote", "add", "origin", remote.as_uri()], repo, env)
    # Push main only, with -u so main (unlike topic) has an upstream.
    # Topic's commit B stays unpushed: there is no origin/topic ref.
    run(["git", "push", "-u", "origin", "main"], repo, env)

    assert output(["git", "rev-parse", "--show-toplevel"], repo, env) == str(repo.resolve())
    assert output(["git", "branch", "--show-current"], repo, env) == "main"
    assert output(["git", "rev-parse", "main"], repo, env) == commit_c
    assert output(["git", "rev-parse", "topic"], repo, env) == commit_b
    assert output(["git", "rev-parse", "HEAD^"], repo, env) == commit_a
    assert output(["git", "config", "--local", "--get", "user.name"], repo, env) == AUTHOR_NAME
    assert output(["git", "config", "--local", "--get", "user.email"], repo, env) == AUTHOR_EMAIL
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    assert bare_refs(remote, repo, env, "refs/heads/") == [
        f"refs/heads/main {commit_c}"
    ]
    assert output(["git", "rev-parse", "--abbrev-ref", "main@{u}"], repo, env) == "origin/main"
    return env, {"A": commit_a, "B": commit_b, "C": commit_c}


def main():
    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "topic appends beta\\n to notes.txt",
            "C": "main creates todo.txt containing one\\n",
        },
        "current_branch_before_fix": "topic at commit B",
        "remote": "second local bare repository configured as origin using file:// URL",
        "setup": ["git push -u origin main (main only; topic's B stays unpushed)"],
        "operation": [
            "git log --branches --not --remotes",
            "git log @{u}..",
            "git cherry -v",
        ],
        "fix": "git branch --set-upstream-to=origin/main topic",
        "prediction": (
            "Before the fix, on topic: `git log --branches --not --remotes` lists "
            "exactly B, but `git log @{u}..` fails (exit 128, no upstream "
            "configured for branch 'topic') and `git cherry -v` fails (exit 129, "
            "no tracked remote branch). After `git branch "
            "--set-upstream-to=origin/main topic`, all three commands agree that "
            "exactly B is unpushed; A and C appear in none of them."
        ),
    }
    expected = {
        "before_fix_log_branches_not_remotes_lists_exactly_B": True,
        "before_fix_log_upstream_range_fails_no_upstream": True,
        "before_fix_cherry_fails_no_tracked_remote_branch": True,
        "after_fix_all_three_commands_agree_on_exactly_B": True,
        "after_fix_neither_A_nor_C_listed_as_unpushed": True,
        "remote_has_main_at_C_and_no_topic_ref": True,
        "local_HEAD_branches_index_and_worktree_unchanged_by_the_listing_commands": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T028-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        remote = root / "remote.git"
        env, commits = make_fixture(repo, remote)
        remote_url = remote.as_uri()
        sanitised_url = "file://<temporary>/remote.git"
        b_line = f"{commits['B']} B: add beta"

        run(["git", "switch", "topic"], repo, env)
        before_local = local_snapshot(repo, env)

        # --- Phase 1: the real behaviour before any upstream is set ---
        log_all = run(
            ["git", "log", "--branches", "--not", "--remotes",
             "--format=%H %s"],
            repo, env, check=False,
        )
        log_upstream_before = run(
            ["git", "log", "@{u}..", "--format=%H %s"], repo, env, check=False,
        )
        cherry_before = run(["git", "cherry", "-v"], repo, env, check=False)

        assert log_all.returncode == 0, (
            f"git log --branches --not --remotes failed: {log_all.stderr}"
        )
        assert log_all.stdout.strip().splitlines() == [b_line], (
            f"Expected log --branches --not --remotes to list exactly B, got: "
            f"{log_all.stdout!r}"
        )
        assert log_upstream_before.returncode == 128, (
            "Expected git log @{u}.. on topic with no upstream to exit 128, "
            f"got {log_upstream_before.returncode}: {log_upstream_before.stdout!r}"
        )
        assert "no upstream configured for branch 'topic'" in log_upstream_before.stderr, (
            f"Expected 'no upstream configured' diagnostic, got: "
            f"{log_upstream_before.stderr!r}"
        )
        assert cherry_before.returncode == 129, (
            "Expected git cherry -v on topic with no upstream to exit 129, "
            f"got {cherry_before.returncode}: {cherry_before.stdout!r}"
        )
        assert "Could not find a tracked remote branch" in cherry_before.stderr, (
            f"Expected 'Could not find a tracked remote branch' diagnostic, got: "
            f"{cherry_before.stderr!r}"
        )

        # --- The fix: point topic at origin/main as its upstream ---
        fix = run(
            ["git", "branch", "--set-upstream-to=origin/main", "topic"],
            repo, env, check=False,
        )
        assert fix.returncode == 0, f"Setting topic's upstream failed: {fix.stderr}"
        assert output(
            ["git", "config", "--local", "--get", "branch.topic.remote"], repo, env
        ) == "origin"
        assert output(
            ["git", "config", "--local", "--get", "branch.topic.merge"], repo, env
        ) == "refs/heads/main"
        assert output(
            ["git", "rev-parse", "--abbrev-ref", "topic@{u}"], repo, env
        ) == "origin/main"

        # --- Phase 2: after the fix, all three commands agree on B ---
        log_all_after = run(
            ["git", "log", "--branches", "--not", "--remotes",
             "--format=%H %s"],
            repo, env, check=False,
        )
        log_upstream_after = run(
            ["git", "log", "@{u}..", "--format=%H %s"], repo, env, check=False,
        )
        cherry_after = run(["git", "cherry", "-v"], repo, env, check=False)

        assert log_all_after.returncode == 0
        assert log_upstream_after.returncode == 0, (
            f"git log @{{u}}.. still failed after setting upstream: "
            f"{log_upstream_after.stderr}"
        )
        assert cherry_after.returncode == 0, (
            f"git cherry -v still failed after setting upstream: {cherry_after.stderr}"
        )
        assert log_all_after.stdout.strip().splitlines() == [b_line]
        assert log_upstream_after.stdout.strip().splitlines() == [b_line]
        assert cherry_after.stdout.strip().splitlines() == [f"+ {b_line}"]
        for name, text in [
            ("log --branches --not --remotes", log_all_after.stdout),
            ("log @{u}..", log_upstream_after.stdout),
            ("cherry -v", cherry_after.stdout),
        ]:
            assert commits["A"] not in text, f"A listed as unpushed by {name}"
            assert commits["C"] not in text, f"C listed as unpushed by {name}"

        after_local = local_snapshot(repo, env)
        assert before_local == after_local, (
            "Listing commands changed local state: "
            f"before={before_local!r} after={after_local!r}"
        )
        assert bare_refs(remote, repo, env, "refs/heads/") == [
            f"refs/heads/main {commits['C']}"
        ]
        assert output(["git", "rev-parse", "topic"], repo, env) == commits["B"]
        assert output(["git", "rev-parse", "main"], repo, env) == commits["C"]

        actual = {
            "commit_ids": commits,
            "remote_url": sanitised_url,
            "prediction": inputs["prediction"],
            "before_fix": {
                "log_branches_not_remotes": {
                    "command": ["git", "log", "--branches", "--not", "--remotes"],
                    "returncode": log_all.returncode,
                    "stdout": log_all.stdout,
                    "stderr": log_all.stderr,
                },
                "log_upstream_range": {
                    "command": ["git", "log", "@{u}.."],
                    "returncode": log_upstream_before.returncode,
                    "stdout": log_upstream_before.stdout,
                    "stderr": log_upstream_before.stderr,
                },
                "cherry": {
                    "command": ["git", "cherry", "-v"],
                    "returncode": cherry_before.returncode,
                    "stdout": cherry_before.stdout,
                    "stderr": cherry_before.stderr,
                },
            },
            "fix": {
                "command": ["git", "branch", "--set-upstream-to=origin/main", "topic"],
                "returncode": fix.returncode,
                "stdout": fix.stdout.replace(remote_url, sanitised_url),
                "stderr": fix.stderr.replace(remote_url, sanitised_url),
            },
            "after_fix": {
                "log_branches_not_remotes": {
                    "command": ["git", "log", "--branches", "--not", "--remotes"],
                    "returncode": log_all_after.returncode,
                    "stdout": log_all_after.stdout,
                    "stderr": log_all_after.stderr,
                },
                "log_upstream_range": {
                    "command": ["git", "log", "@{u}.."],
                    "returncode": log_upstream_after.returncode,
                    "stdout": log_upstream_after.stdout,
                    "stderr": log_upstream_after.stderr,
                },
                "cherry": {
                    "command": ["git", "cherry", "-v"],
                    "returncode": cherry_after.returncode,
                    "stdout": cherry_after.stdout,
                    "stderr": cherry_after.stderr,
                },
            },
            "local_before_listing": before_local,
            "local_after_listing": after_local,
            "remote_branch_refs_after": bare_refs(remote, repo, env, "refs/heads/"),
            "answer": (
                "Before an upstream is set, only `git log --branches --not "
                "--remotes` works on topic (it lists exactly B); `git log "
                "@{u}..` exits 128 and `git cherry -v` exits 129. After "
                "`git branch --set-upstream-to=origin/main topic`, all three "
                "commands agree that exactly commit B is unpushed; A and C "
                "are listed by none of them, and the listing commands change "
                "no local state."
            ),
            "assertions": {
                "before_fix_log_branches_not_remotes_lists_exactly_B": (
                    log_all.returncode == 0
                    and log_all.stdout.strip().splitlines() == [b_line]
                ),
                "before_fix_log_upstream_range_fails_no_upstream": (
                    log_upstream_before.returncode == 128
                    and "no upstream configured for branch 'topic'"
                    in log_upstream_before.stderr
                ),
                "before_fix_cherry_fails_no_tracked_remote_branch": (
                    cherry_before.returncode == 129
                    and "Could not find a tracked remote branch"
                    in cherry_before.stderr
                ),
                "after_fix_all_three_commands_agree_on_exactly_B": (
                    log_all_after.stdout.strip().splitlines() == [b_line]
                    and log_upstream_after.stdout.strip().splitlines() == [b_line]
                    and cherry_after.stdout.strip().splitlines() == [f"+ {b_line}"]
                ),
                "after_fix_neither_A_nor_C_listed_as_unpushed": all(
                    commits["A"] not in text and commits["C"] not in text
                    for text in [
                        log_all_after.stdout,
                        log_upstream_after.stdout,
                        cherry_after.stdout,
                    ]
                ),
                "remote_has_main_at_C_and_no_topic_ref": (
                    bare_refs(remote, repo, env, "refs/heads/")
                    == [f"refs/heads/main {commits['C']}"]
                ),
                "local_HEAD_branches_index_and_worktree_unchanged_by_the_listing_commands": (
                    before_local == after_local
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
    print("PASS: after setting topic's upstream, all three commands agree exactly B is unpushed (and @{u}../cherry fail without it)")


if __name__ == "__main__":
    main()
