#!/usr/bin/env python3
"""Check `git clone repo.bundle -b topic` vs plain `git clone repo.bundle`.

The bundle is created with HEAD included (`git bundle create repo.bundle
HEAD main topic`) so the bundle records a HEAD. Cloning with `-b topic`
checks out topic at B; a plain clone checks out the bundle HEAD, main at C.
Both clones receive the same object set (A, B, C).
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


def read_if_exists(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def local_snapshot(repo, env):
    return {
        "head": output(["git", "rev-parse", "HEAD"], repo, env),
        "head_ref": output(["git", "symbolic-ref", "HEAD"], repo, env),
        "branch": output(["git", "branch", "--show-current"], repo, env),
        "branch_refs": refs(repo, env, "refs/heads/"),
        "remote_refs": refs(repo, env, "refs/remotes/"),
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
        "rev_list_all": sorted(
            output(["git", "rev-list", "--all"], repo, env).splitlines()
        ),
        "rev_list_count": output(["git", "rev-list", "--count", "--all"], repo, env),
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
        "bundle": "git bundle create repo.bundle HEAD main topic",
        "operation_with_flag": ["git", "clone", "repo.bundle", "withb", "-b", "topic"],
        "operation_plain": ["git", "clone", "repo.bundle", "plain"],
        "prediction": (
            "The bundle records HEAD (main at C), main at C, and topic at B. "
            "Cloning with -b topic checks out topic at B (notes.txt is "
            "alpha\\nbeta\\n, no todo.txt). A plain clone checks out the "
            "bundle HEAD, main at C (notes.txt is alpha\\n, todo.txt is "
            "one\\n). Both clones hold the same objects: A, B, and C."
        ),
    }
    expected = {
        "bundle_created_and_verified": True,
        "bundle_heads_are_HEAD_main_and_topic": True,
        "clone_with_b_topic_checks_out_topic_at_B": True,
        "plain_clone_checks_out_main_at_C": True,
        "object_sets_match": True,
        "source_repo_unchanged": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T026-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        repo.mkdir()
        env, commits = make_fixture(repo)
        bundle = repo / "repo.bundle"

        create = run(
            ["git", "bundle", "create", "repo.bundle", "HEAD", "main", "topic"],
            repo,
            env,
            check=False,
        )
        assert create.returncode == 0, f"git bundle create failed: {create.stderr}"
        assert bundle.exists(), "repo.bundle was not created"
        verify = run(["git", "bundle", "verify", "repo.bundle"], repo, env, check=False)
        assert verify.returncode == 0, f"git bundle verify failed: {verify.stderr}"
        heads = output(["git", "bundle", "list-heads", "repo.bundle"], repo, env).splitlines()
        assert heads == [
            f"{commits['C']} HEAD",
            f"{commits['C']} refs/heads/main",
            f"{commits['B']} refs/heads/topic",
        ], f"bundle heads are {heads!r}"

        source_before = local_snapshot(repo, env)

        clone_topic = run(
            ["git", "clone", str(bundle), "withb", "-b", "topic"],
            root,
            env,
            check=False,
        )
        assert clone_topic.returncode == 0, (
            f"git clone repo.bundle withb -b topic failed: {clone_topic.stderr}"
        )
        clone_plain = run(
            ["git", "clone", str(bundle), "plain"],
            root,
            env,
            check=False,
        )
        assert clone_plain.returncode == 0, (
            f"plain git clone repo.bundle failed: {clone_plain.stderr}"
        )

        withb = root / "withb"
        plain = root / "plain"
        snap_topic = local_snapshot(withb, env)
        snap_plain = local_snapshot(plain, env)
        source_after = local_snapshot(repo, env)

        # Clone with -b topic: checked-out branch is topic at B.
        assert snap_topic["branch"] == "topic", (
            f"clone -b topic checked out {snap_topic['branch']!r}, expected 'topic'"
        )
        assert snap_topic["head"] == commits["B"], (
            f"clone -b topic HEAD is {snap_topic['head']}, expected B {commits['B']}"
        )
        assert snap_topic["head_ref"] == "refs/heads/topic"
        assert snap_topic["notes"] == "alpha\nbeta\n"
        assert snap_topic["todo"] is None, (
            "todo.txt is created by commit C on main, so it must not exist in the topic clone"
        )
        assert snap_topic["status"] == ""
        assert snap_topic["staged_files"] == [] and snap_topic["unstaged_files"] == []

        # Plain clone: checked-out branch is the bundle HEAD, main at C.
        assert snap_plain["branch"] == "main", (
            f"plain clone checked out {snap_plain['branch']!r}, expected 'main'"
        )
        assert snap_plain["head"] == commits["C"], (
            f"plain clone HEAD is {snap_plain['head']}, expected C {commits['C']}"
        )
        assert snap_plain["head_ref"] == "refs/heads/main"
        assert snap_plain["notes"] == "alpha\n"
        assert snap_plain["todo"] == "one\n"
        assert snap_plain["status"] == ""
        assert snap_plain["staged_files"] == [] and snap_plain["unstaged_files"] == []

        # The two clones differ in checked-out branch and HEAD, as stated.
        assert snap_topic["head"] != snap_plain["head"]
        assert snap_topic["branch"] != snap_plain["branch"]

        # Both clones fetched the same refs and the same objects.
        assert snap_topic["remote_refs"] == snap_plain["remote_refs"] == [
            f"refs/remotes/origin/HEAD {commits['C']}",
            f"refs/remotes/origin/main {commits['C']}",
            f"refs/remotes/origin/topic {commits['B']}",
        ]
        assert snap_topic["rev_list_all"] == snap_plain["rev_list_all"] == sorted(
            [commits["A"], commits["B"], commits["C"]]
        )
        assert snap_topic["rev_list_count"] == snap_plain["rev_list_count"] == "3"

        # The source repo is untouched by bundling and cloning.
        assert source_before == source_after
        assert source_after["head"] == commits["C"]
        assert source_after["branch_refs"] == [
            f"refs/heads/main {commits['C']}", f"refs/heads/topic {commits['B']}"
        ]

        def sanitize(text):
            return text.replace(str(root), "file://<temporary>")

        actual = {
            "commit_ids": commits,
            "bundle": "repo.bundle",
            "bundle_create": {
                "command": ["git", "bundle", "create", "repo.bundle", "HEAD", "main", "topic"],
                "command_returncode": create.returncode,
                "command_stdout": sanitize(create.stdout),
                "command_stderr": sanitize(create.stderr),
            },
            "bundle_verify": {
                "command": ["git", "bundle", "verify", "repo.bundle"],
                "command_returncode": verify.returncode,
                "command_stdout": sanitize(verify.stdout),
                "command_stderr": sanitize(verify.stderr),
            },
            "bundle_heads": heads,
            "clone_with_b_topic": {
                "command": ["git", "clone", "repo.bundle", "withb", "-b", "topic"],
                "command_returncode": clone_topic.returncode,
                "command_stdout": sanitize(clone_topic.stdout),
                "command_stderr": sanitize(clone_topic.stderr),
                "snapshot": snap_topic,
            },
            "clone_plain": {
                "command": ["git", "clone", "repo.bundle", "plain"],
                "command_returncode": clone_plain.returncode,
                "command_stdout": sanitize(clone_plain.stdout),
                "command_stderr": sanitize(clone_plain.stderr),
                "snapshot": snap_plain,
            },
            "source_before": source_before,
            "source_after": source_after,
            "assertions": {
                "bundle_created_and_verified": (
                    create.returncode == 0 and bundle.exists() and verify.returncode == 0
                ),
                "bundle_heads_are_HEAD_main_and_topic": heads == [
                    f"{commits['C']} HEAD",
                    f"{commits['C']} refs/heads/main",
                    f"{commits['B']} refs/heads/topic",
                ],
                "clone_with_b_topic_checks_out_topic_at_B": (
                    clone_topic.returncode == 0
                    and snap_topic["branch"] == "topic"
                    and snap_topic["head"] == commits["B"]
                    and snap_topic["notes"] == "alpha\nbeta\n"
                    and snap_topic["todo"] is None
                ),
                "plain_clone_checks_out_main_at_C": (
                    clone_plain.returncode == 0
                    and snap_plain["branch"] == "main"
                    and snap_plain["head"] == commits["C"]
                    and snap_plain["notes"] == "alpha\n"
                    and snap_plain["todo"] == "one\n"
                ),
                "object_sets_match": (
                    snap_topic["rev_list_all"] == snap_plain["rev_list_all"]
                    == sorted([commits["A"], commits["B"], commits["C"]])
                    and snap_topic["rev_list_count"] == snap_plain["rev_list_count"] == "3"
                    and snap_topic["remote_refs"] == snap_plain["remote_refs"]
                ),
                "source_repo_unchanged": source_before == source_after,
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
        "PASS: clone -b topic checks out topic at B; plain clone checks out "
        "main at C; both clones hold the same objects A, B, C"
    )


if __name__ == "__main__":
    main()
