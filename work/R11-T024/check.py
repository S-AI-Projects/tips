#!/usr/bin/env python3
"""Check rerere records a conflict resolution once and reuses it on re-merge.

Fixture: standard A/B/C (main, topic at B), plus a conflicting edit on top:
D on main changes line 1 of notes.txt to "alpha-main", E on topic changes the
same line to "alpha-topic". On topic, merging main conflicts; resolving once
records the resolution in .git/rr-cache; after `git reset --hard E`, merging
main again reuses the recorded resolution in the working tree -- but the
merge still exits non-zero and the path stays unmerged until
`git add notes.txt && git commit`.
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
RESOLUTION = "alpha-resolved\nbeta\n"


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


def read_if_exists(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def make_fixture(repo, env):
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

    # Conflicting edit on top of the standard fixture: main and topic change
    # the SAME line of notes.txt differently, so merging them must conflict.
    (repo / "notes.txt").write_text("alpha-main\n", encoding="utf-8")
    run(["git", "add", "notes.txt"], repo, env)
    run(["git", "commit", "-m", "D: main edits notes line 1"], repo, env)
    commit_d = output(["git", "rev-parse", "HEAD"], repo, env)

    run(["git", "switch", "topic"], repo, env)
    (repo / "notes.txt").write_text("alpha-topic\nbeta\n", encoding="utf-8")
    run(["git", "add", "notes.txt"], repo, env)
    run(["git", "commit", "-m", "E: topic edits notes line 1"], repo, env)
    commit_e = output(["git", "rev-parse", "HEAD"], repo, env)

    assert output(["git", "rev-parse", "--show-toplevel"], repo, env) == str(repo.resolve())
    assert output(["git", "branch", "--show-current"], repo, env) == "topic"
    assert output(["git", "rev-parse", "main"], repo, env) == commit_d
    assert output(["git", "rev-parse", "topic"], repo, env) == commit_e
    assert output(["git", "rev-parse", "HEAD^"], repo, env) == commit_b
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    return {"A": commit_a, "B": commit_b, "C": commit_c, "D": commit_d, "E": commit_e}


def rr_cache_files(repo):
    cache = repo / ".git" / "rr-cache"
    if not cache.exists():
        return []
    return sorted(str(p.relative_to(repo)) for p in cache.rglob("*") if p.is_file())


def unmerged_paths(repo, env):
    return output(["git", "ls-files", "-u"], repo, env).splitlines()


def main():
    real_home = pathlib.Path(os.environ["HOME"])
    real_gitconfig = real_home / ".gitconfig"
    real_gitconfig_before = (
        real_gitconfig.read_text(encoding="utf-8") if real_gitconfig.exists() else None
    )

    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "topic appends beta\\n to notes.txt",
            "C": "main creates todo.txt containing one\\n",
            "D": "main changes line 1 of notes.txt to alpha-main\\n",
            "E": "topic changes line 1 of notes.txt to alpha-topic\\n",
        },
        "branch_at_B": "topic",
        "current_branch": "topic at commit E",
        "default_branch": "main at commit D",
        "operation": ["git", "config", "--global", "rerere.enabled", "1"],
        "prediction": (
            "With rerere enabled, the first merge of main into topic conflicts "
            "on notes.txt and the resolution is recorded in .git/rr-cache. "
            "After git reset --hard to E, merging main again reuses the recorded "
            "resolution in the working tree (notes.txt equals the resolution, no "
            "markers), but the merge still exits non-zero and notes.txt stays "
            "unmerged until git add notes.txt && git commit, which creates a "
            "merge commit with parents E and D. The real ~/.gitconfig is untouched."
        ),
    }
    expected = {
        "rerere_enabled_in_temp_global_config": True,
        "first_merge_conflicts_and_records_preimage": True,
        "resolution_recorded_in_rr_cache": True,
        "first_merge_commit_parents_are_E_and_D": True,
        "second_merge_reuses_recorded_resolution": True,
        "second_merge_still_needs_git_add_and_commit": True,
        "second_merge_commit_parents_are_E_and_D": True,
        "main_ref_unchanged_at_D": True,
        "real_gitconfig_untouched": True,
    }

    with tempfile.TemporaryDirectory(prefix="R11-T024-") as temporary:
        root = pathlib.Path(temporary)
        home = root / "home"
        home.mkdir()
        global_config = root / "global.gitconfig"
        repo = root / "repo"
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
                # The guide's --global anchor writes here, never to the real
                # ~/.gitconfig; HOME is a temp dir too, so nothing can leak.
                "GIT_CONFIG_GLOBAL": str(global_config),
                "HOME": str(home),
            }
        )
        commits = make_fixture(repo, env)

        # Enable rerere with the guide's exact anchor, against the temp
        # global config file. (A --local rerere.enabled does not survive on
        # this VM: the git wrapper strips non-allowlisted local config keys.)
        enable = run(
            ["git", "config", "--global", "rerere.enabled", "1"], repo, env
        )
        rerere_value = output(
            ["git", "config", "--global", "--get", "--type=bool", "rerere.enabled"],
            repo,
            env,
        )
        global_config_text = global_config.read_text(encoding="utf-8")

        assert enable.returncode == 0, f"enabling rerere failed: {enable.stderr}"
        assert rerere_value == "true", (
            f"rerere.enabled should read back as true, got {rerere_value!r}"
        )
        assert "enabled = 1" in global_config_text, (
            f"temp global config should hold 'enabled = 1', got {global_config_text!r}"
        )
        assert rr_cache_files(repo) == [], "rr-cache must not exist before any merge"

        # First merge: topic merges main. It must conflict on notes.txt.
        merge1 = run(["git", "merge", "main"], repo, env, check=False)
        notes_after_merge1 = read_if_exists(repo / "notes.txt")
        status_after_merge1 = output(
            ["git", "status", "--porcelain=v1"], repo, env
        )

        assert merge1.returncode != 0, "first merge must fail with a conflict"
        assert "CONFLICT (content): Merge conflict in notes.txt" in merge1.stdout, (
            f"first merge should report the notes.txt conflict, got stdout {merge1.stdout!r}"
        )
        assert "Recorded preimage for 'notes.txt'" in merge1.stderr, (
            f"first merge should record the preimage, got stderr {merge1.stderr!r}"
        )
        assert "UU notes.txt" in status_after_merge1.splitlines(), (
            f"notes.txt must be unmerged (UU) after the first merge, status {status_after_merge1!r}"
        )
        assert "<<<<<<<" in (notes_after_merge1 or ""), (
            "notes.txt must carry conflict markers after the first merge"
        )

        # Resolve once, by hand, and commit the merge.
        (repo / "notes.txt").write_text(RESOLUTION, encoding="utf-8")
        run(["git", "add", "notes.txt"], repo, env)
        resolve_commit = run(
            ["git", "commit", "-m", "M: merge main into topic (resolved)"],
            repo,
            env,
        )
        merge_commit = output(["git", "rev-parse", "HEAD"], repo, env)
        parents_m = [
            output(["git", "rev-parse", "HEAD^1"], repo, env),
            output(["git", "rev-parse", "HEAD^2"], repo, env),
        ]
        cache_after_resolve = rr_cache_files(repo)
        postimages = [
            p for p in cache_after_resolve if p.endswith("/postimage")
        ]
        postimage_text = (
            (repo / postimages[0]).read_text(encoding="utf-8")
            if postimages
            else None
        )
        status_after_resolve = output(
            ["git", "status", "--porcelain=v1"], repo, env
        )

        assert resolve_commit.returncode == 0, (
            f"committing the resolved merge failed: {resolve_commit.stderr}"
        )
        assert "Recorded resolution for 'notes.txt'." in resolve_commit.stderr, (
            f"committing should record the resolution, got stderr {resolve_commit.stderr!r}"
        )
        assert parents_m == [commits["E"], commits["D"]], (
            f"first merge commit parents should be [E, D], got {parents_m}"
        )
        assert len(postimages) == 1, (
            f"rr-cache should hold exactly one postimage, got {cache_after_resolve}"
        )
        assert postimage_text == RESOLUTION, (
            f"recorded postimage should be the resolution, got {postimage_text!r}"
        )
        assert status_after_resolve == "", "status must be clean after the merge commit"
        assert read_if_exists(repo / "notes.txt") == RESOLUTION
        assert read_if_exists(repo / "todo.txt") == "one\n", (
            "todo.txt (from main) must be merged into topic"
        )
        assert output(["git", "rev-parse", "main"], repo, env) == commits["D"], (
            "merging into topic must not move main"
        )

        # Reset topic to E and merge main again: rerere must reuse the
        # recorded resolution in the working tree.
        run(["git", "reset", "--hard", commits["E"]], repo, env)
        assert output(["git", "rev-parse", "HEAD"], repo, env) == commits["E"]
        assert read_if_exists(repo / "notes.txt") == "alpha-topic\nbeta\n"
        assert read_if_exists(repo / "todo.txt") is None, (
            "todo.txt must be gone again after resetting topic to E"
        )

        merge2 = run(["git", "merge", "main"], repo, env, check=False)
        notes_after_merge2 = read_if_exists(repo / "notes.txt")
        status_after_merge2 = output(
            ["git", "status", "--porcelain=v1"], repo, env
        )
        unmerged_after_merge2 = unmerged_paths(repo, env)

        assert merge2.returncode != 0, (
            "re-merge must still exit non-zero: rerere fills in the content "
            "but does not commit the merge for you"
        )
        assert "Resolved 'notes.txt' using previous resolution." in merge2.stderr, (
            f"re-merge should reuse the recorded resolution, got stderr {merge2.stderr!r}"
        )
        assert notes_after_merge2 == RESOLUTION, (
            f"re-merged notes.txt should equal the recorded resolution, got {notes_after_merge2!r}"
        )
        assert "<<<<<<<" not in (notes_after_merge2 or ""), (
            "re-merged notes.txt must have no conflict markers"
        )
        assert any("notes.txt" in line for line in unmerged_after_merge2), (
            f"notes.txt must still be unmerged after the re-merge, ls-files -u gave {unmerged_after_merge2}"
        )
        assert "UU notes.txt" in status_after_merge2.splitlines(), (
            f"notes.txt must be UU after the re-merge, status {status_after_merge2!r}"
        )

        # The merge only completes after an explicit add + commit.
        run(["git", "add", "notes.txt"], repo, env)
        run(
            ["git", "commit", "-m", "M2: merge main into topic (rerere reuse)"],
            repo,
            env,
        )
        merge_commit2 = output(["git", "rev-parse", "HEAD"], repo, env)
        parents_m2 = [
            output(["git", "rev-parse", "HEAD^1"], repo, env),
            output(["git", "rev-parse", "HEAD^2"], repo, env),
        ]
        status_final = output(["git", "status", "--porcelain=v1"], repo, env)

        assert parents_m2 == [commits["E"], commits["D"]], (
            f"second merge commit parents should be [E, D], got {parents_m2}"
        )
        assert status_final == "", "status must be clean after the second merge commit"
        assert read_if_exists(repo / "notes.txt") == RESOLUTION
        assert output(["git", "rev-parse", "main"], repo, env) == commits["D"], (
            "merging into topic must not move main"
        )
        assert output(["git", "rev-parse", "topic"], repo, env) == merge_commit2

        real_gitconfig_after = (
            real_gitconfig.read_text(encoding="utf-8")
            if real_gitconfig.exists()
            else None
        )
        assert real_gitconfig_after == real_gitconfig_before, (
            "the real ~/.gitconfig must be untouched by the check"
        )
        assert not (home / ".gitconfig").exists(), (
            "no .gitconfig may appear in the temp HOME either"
        )

        actual = {
            "commit_ids": commits,
            "merge_commit_first": merge_commit,
            "merge_commit_second": merge_commit2,
            "resolution": RESOLUTION,
            "temp_global_config": global_config_text,
            "rerere_enabled_bool": rerere_value,
            "real_gitconfig_before": real_gitconfig_before,
            "real_gitconfig_after": real_gitconfig_after,
            "rr_cache_before_first_merge": [],
            "rr_cache_after_resolution": cache_after_resolve,
            "recorded_postimage": postimage_text,
            "first_merge": {
                "command": ["git", "merge", "main"],
                "command_returncode": merge1.returncode,
                "command_stdout": merge1.stdout,
                "command_stderr": merge1.stderr,
                "notes_txt": notes_after_merge1,
                "status": status_after_merge1,
            },
            "resolve_commit": {
                "command_returncode": resolve_commit.returncode,
                "command_stdout": resolve_commit.stdout,
                "command_stderr": resolve_commit.stderr,
                "merge_commit_parents": parents_m,
            },
            "second_merge": {
                "command": ["git", "merge", "main"],
                "command_returncode": merge2.returncode,
                "command_stdout": merge2.stdout,
                "command_stderr": merge2.stderr,
                "notes_txt": notes_after_merge2,
                "status": status_after_merge2,
                "unmerged_paths": unmerged_after_merge2,
            },
            "second_merge_commit": {
                "merge_commit_parents": parents_m2,
                "status_after_commit": status_final,
            },
            "assertions": {
                "rerere_enabled_in_temp_global_config": (
                    enable.returncode == 0 and rerere_value == "true"
                ),
                "first_merge_conflicts_and_records_preimage": (
                    merge1.returncode != 0
                    and "CONFLICT (content): Merge conflict in notes.txt" in merge1.stdout
                    and "Recorded preimage for 'notes.txt'" in merge1.stderr
                    and "<<<<<<<" in (notes_after_merge1 or "")
                ),
                "resolution_recorded_in_rr_cache": (
                    len(postimages) == 1 and postimage_text == RESOLUTION
                ),
                "first_merge_commit_parents_are_E_and_D": parents_m
                == [commits["E"], commits["D"]],
                "second_merge_reuses_recorded_resolution": (
                    merge2.returncode != 0
                    and "Resolved 'notes.txt' using previous resolution." in merge2.stderr
                    and notes_after_merge2 == RESOLUTION
                    and "<<<<<<<" not in (notes_after_merge2 or "")
                ),
                "second_merge_still_needs_git_add_and_commit": any(
                    "notes.txt" in line for line in unmerged_after_merge2
                ),
                "second_merge_commit_parents_are_E_and_D": parents_m2
                == [commits["E"], commits["D"]],
                "main_ref_unchanged_at_D": output(
                    ["git", "rev-parse", "main"], repo, env
                )
                == commits["D"],
                "real_gitconfig_untouched": (
                    real_gitconfig_after == real_gitconfig_before
                ),
            },
        }
        actual_sanitized = json.loads(
            json.dumps(actual).replace(str(root), "file://<temporary>")
        )

    (HERE / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
    (HERE / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    (HERE / "actual.json").write_text(
        json.dumps(actual_sanitized, indent=2) + "\n", encoding="utf-8"
    )
    versions = "\n".join(
        [
            run(["git", "--version"], HERE).stdout.strip(),
            run(["python3", "--version"], HERE).stdout.strip(),
        ]
    ) + "\n"
    (HERE / "versions.txt").write_text(versions, encoding="utf-8")
    print(
        "PASS: rerere records the resolution in .git/rr-cache and reuses it on "
        "re-merge (content restored, no markers), but the re-merge still exits "
        "non-zero until git add + commit; main stays at D; real ~/.gitconfig untouched"
    )


if __name__ == "__main__":
    main()
