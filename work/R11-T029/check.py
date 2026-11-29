#!/usr/bin/env python3
"""Check what `git ls-files -t` lists: tracked files with `H` (cached).

Fixture: temp repo, branch `main`, author Course Student
<student@example.invalid>, commit A creates notes.txt with "alpha\\n",
commit B (branch `topic` created at B) appends "beta\\n", commit C on
`main` adds todo.txt with "one\\n". No remote is needed: `git ls-files`
is a purely local index read.
"""

import hashlib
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


def ls_files(repo, env):
    """Return the lines of `git ls-files -t` in the repo."""
    result = run(["git", "ls-files", "-t"], repo, env, check=False)
    assert result.returncode == 0, (
        f"`git ls-files -t` failed: returncode={result.returncode} "
        f"stderr={result.stderr!r}"
    )
    assert result.stderr == "", f"`git ls-files -t` wrote to stderr: {result.stderr!r}"
    return result.stdout.splitlines()


def global_gitconfig_digest():
    """Digest of the real ~/.gitconfig (or None if it does not exist)."""
    path = pathlib.Path.home() / ".gitconfig"
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    assert (repo / "notes.txt").read_text(encoding="utf-8") == "alpha\n"
    assert (repo / "todo.txt").read_text(encoding="utf-8") == "one\n"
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
        "remote": "none needed: git ls-files reads the local index only",
        "operation": ["git", "ls-files", "-t"],
        "prediction": (
            "On main, `git ls-files -t` lists exactly `H notes.txt` and "
            "`H todo.txt` (H = cached/tracked). An untracked file does not "
            "appear, a staged-but-uncommitted file still appears as H, and "
            "on topic only `H notes.txt` appears because todo.txt was added "
            "on main after B."
        ),
    }
    expected = {
        "on_main_tracked_files_are_H_notes_and_H_todo": True,
        "untracked_file_does_not_appear": True,
        "staged_but_uncommitted_file_still_shows_H": True,
        "on_topic_only_H_notes_appears": True,
        "global_gitconfig_untouched": True,
    }

    gitconfig_before = global_gitconfig_digest()

    with tempfile.TemporaryDirectory(prefix="R11-T029-") as temporary:
        root = pathlib.Path(temporary)
        repo = root / "repo"
        env, commits = make_fixture(repo)

        # 1. On main at C: exactly the two committed files, both H.
        on_main = ls_files(repo, env)
        assert on_main == ["H notes.txt", "H todo.txt"], (
            f"on main expected ['H notes.txt', 'H todo.txt'], got {on_main!r}"
        )

        # 2. An untracked file must NOT appear.
        (repo / "scratch.txt").write_text("draft\n", encoding="utf-8")
        with_untracked = ls_files(repo, env)
        assert with_untracked == ["H notes.txt", "H todo.txt"], (
            f"untracked scratch.txt must not appear, got {with_untracked!r}"
        )
        assert not any("scratch.txt" in line for line in with_untracked), (
            f"untracked scratch.txt appeared in {with_untracked!r}"
        )

        # 3. A staged-but-uncommitted file still shows H.
        (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
        run(["git", "add", "staged.txt"], repo, env)
        with_staged = ls_files(repo, env)
        assert with_staged == ["H notes.txt", "H staged.txt", "H todo.txt"], (
            f"staged staged.txt must appear as H, got {with_staged!r}"
        )
        assert "H staged.txt" in with_staged
        # Staging changed only the index: HEAD and the committed files agree.
        assert output(["git", "rev-parse", "HEAD"], repo, env) == commits["C"]
        assert output(["git", "rev-parse", "main"], repo, env) == commits["C"]
        assert output(["git", "rev-parse", "topic"], repo, env) == commits["B"]

        # 4. On topic at B, todo.txt (added on main in C) is not tracked.
        # Stash the staged/untracked extras out of the way first so the
        # switch is clean, then restore them afterwards.
        run(["git", "stash", "push", "-u", "-m", "temp extras"], repo, env)
        assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
        run(["git", "switch", "topic"], repo, env)
        on_topic = ls_files(repo, env)
        assert on_topic == ["H notes.txt"], (
            f"on topic expected ['H notes.txt'], got {on_topic!r}"
        )
        assert not any("todo.txt" in line for line in on_topic), (
            f"todo.txt must not appear on topic, got {on_topic!r}"
        )
        run(["git", "switch", "main"], repo, env)
        run(["git", "stash", "pop"], repo, env)
        restored = ls_files(repo, env)
        assert restored == ["H notes.txt", "H staged.txt", "H todo.txt"], (
            f"after returning to main expected staged listing back, got {restored!r}"
        )

        gitconfig_after = global_gitconfig_digest()
        assert gitconfig_before == gitconfig_after, (
            "real ~/.gitconfig changed during the check"
        )
        assert env["GIT_CONFIG_GLOBAL"] == os.devnull
        assert env["GIT_CONFIG_NOSYSTEM"] == "1"

        actual = {
            "commit_ids": commits,
            "current_branch": "main at commit C",
            "command": ["git", "ls-files", "-t"],
            "on_main": on_main,
            "with_untracked_scratch_txt": with_untracked,
            "with_staged_staged_txt": with_staged,
            "on_topic": on_topic,
            "restored_on_main": restored,
            "global_gitconfig_digest_before": gitconfig_before,
            "global_gitconfig_digest_after": gitconfig_after,
            "global_gitconfig_untouched": gitconfig_before == gitconfig_after,
            "answer": (
                "On main, `git ls-files -t` lists `H notes.txt` and "
                "`H todo.txt`; untracked scratch.txt does not appear; "
                "staged-but-uncommitted staged.txt still shows `H`; on "
                "topic only `H notes.txt` appears."
            ),
            "assertions": {
                "on_main_tracked_files_are_H_notes_and_H_todo": on_main
                == ["H notes.txt", "H todo.txt"],
                "untracked_file_does_not_appear": (
                    with_untracked == ["H notes.txt", "H todo.txt"]
                    and not any("scratch.txt" in line for line in with_untracked)
                ),
                "staged_but_uncommitted_file_still_shows_H": (
                    with_staged == ["H notes.txt", "H staged.txt", "H todo.txt"]
                ),
                "on_topic_only_H_notes_appears": on_topic == ["H notes.txt"],
                "global_gitconfig_untouched": gitconfig_before == gitconfig_after,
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
        "PASS: git ls-files -t lists H notes.txt and H todo.txt on main; "
        "untracked scratch.txt absent, staged staged.txt still H, "
        "topic lists only H notes.txt"
    )


if __name__ == "__main__":
    main()
