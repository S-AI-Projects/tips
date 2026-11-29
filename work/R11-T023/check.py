#!/usr/bin/env python3
"""Check `git config --global init.defaultBranch main` and recovery from a
wrong value, all inside temporary config and temporary repositories."""

import json
import os
import pathlib
import pwd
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


def fresh_head_name(path, env):
    """Initialise a new repo at path and return its unborn HEAD branch name."""
    run(["git", "init", path], path.parent, env)
    return output(["git", "symbolic-ref", "--short", "HEAD"], path, env)


def real_gitconfig_snapshot():
    """Snapshot the real ~/.gitconfig (resolved via passwd, not $HOME)."""
    real_home = pathlib.Path(pwd.getpwuid(os.getuid()).pw_dir)
    real_config = real_home / ".gitconfig"
    if real_config.exists():
        return True, real_config.read_bytes()
    return False, None


def make_fixture(repo, env):
    repo.mkdir()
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
    assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
    return {"A": commit_a, "B": commit_b, "C": commit_c}


def main():
    inputs = {
        "author": {"name": AUTHOR_NAME, "email": AUTHOR_EMAIL},
        "history": {
            "A": "main creates notes.txt containing alpha\\n",
            "B": "topic appends beta\\n to notes.txt",
            "C": "main creates todo.txt containing one\\n",
        },
        "current_branch": "main at commit C",
        "operation": ["git", "config", "--global", "init.defaultBranch", "main"],
        "mistake": (
            "Set the global default to the wrong name with "
            "`git config --global init.defaultBranch master`."
        ),
        "recovery": [
            "git config --global --unset init.defaultBranch",
            "git config --global init.defaultBranch main",
        ],
        "prediction": (
            "With init.defaultBranch set to main, a fresh `git init` creates a "
            "repo whose HEAD is main. After the mistake, a fresh `git init` "
            "creates HEAD master instead. Unsetting and re-setting to main "
            "restores fresh inits to main, but a repo already created while "
            "the wrong value was set keeps its master branch until renamed "
            "with `git branch -m master main` inside that repo."
        ),
        "isolation": (
            "All --global config in this check points at a temporary file "
            "(GIT_CONFIG_GLOBAL inside the temp dir, HOME set to a temp dir); "
            "the real ~/.gitconfig is snapshotted before and after and must "
            "be unchanged."
        ),
    }
    expected = {
        "fresh_init_branch_with_main_set": "main",
        "fresh_init_branch_after_mistake": "master",
        "fresh_init_branch_after_recovery": "main",
        "global_value_after_recovery": "main",
        "repo_created_during_mistake_keeps_old_branch_until_renamed": "master",
        "repo_created_during_mistake_branch_after_rename": "main",
        "real_global_gitconfig_untouched": True,
        "fixture_branches_and_files_unchanged": True,
    }

    real_before_exists, real_before_bytes = real_gitconfig_snapshot()

    with tempfile.TemporaryDirectory(prefix="R11-T023-") as temporary:
        root = pathlib.Path(temporary)
        fake_home = root / "home"
        fake_home.mkdir()
        temp_global = root / "global-gitconfig"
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
                "GIT_CONFIG_GLOBAL": str(temp_global),
                "HOME": str(fake_home),
            }
        )

        repo = root / "repo"
        commits = make_fixture(repo, env)

        # 1. The guide: set the global default to main.
        run(
            ["git", "config", "--global", "init.defaultBranch", "main"],
            repo,
            env,
        )
        assert output(
            ["git", "config", "--global", "--get", "init.defaultBranch"], repo, env
        ) == "main", "global init.defaultBranch was not set to main"
        assert temp_global.exists(), "temp global config file was not created"
        assert "defaultBranch = main" in temp_global.read_text(encoding="utf-8"), (
            "temp global config file does not contain defaultBranch = main"
        )
        fresh_main = root / "fresh-main"
        branch_with_main = fresh_head_name(fresh_main, env)
        assert branch_with_main == "main", (
            f"fresh git init with default main gave HEAD {branch_with_main!r}"
        )

        # 2. The reversible mistake: set the global default to the wrong name.
        run(
            ["git", "config", "--global", "init.defaultBranch", "master"],
            repo,
            env,
        )
        assert output(
            ["git", "config", "--global", "--get", "init.defaultBranch"], repo, env
        ) == "master", "global init.defaultBranch was not changed to master"
        fresh_wrong = root / "fresh-wrong"
        branch_after_mistake = fresh_head_name(fresh_wrong, env)
        assert branch_after_mistake == "master", (
            f"fresh git init after the mistake gave HEAD {branch_after_mistake!r}"
        )

        # 3. Recovery: unset, confirm the key is gone, re-set to main.
        unset = run(
            ["git", "config", "--global", "--unset", "init.defaultBranch"],
            repo,
            env,
        )
        assert unset.returncode == 0, f"--unset failed: {unset.stderr}"
        get_after_unset = run(
            ["git", "config", "--global", "--get", "init.defaultBranch"],
            repo,
            env,
            check=False,
        )
        assert get_after_unset.returncode == 1, (
            "init.defaultBranch still readable after --unset"
        )
        run(
            ["git", "config", "--global", "init.defaultBranch", "main"],
            repo,
            env,
        )
        value_after_recovery = output(
            ["git", "config", "--global", "--get", "init.defaultBranch"], repo, env
        )
        assert value_after_recovery == "main", (
            f"global value after recovery is {value_after_recovery!r}, not 'main'"
        )
        fresh_recovered = root / "fresh-recovered"
        branch_after_recovery = fresh_head_name(fresh_recovered, env)
        assert branch_after_recovery == "main", (
            f"fresh git init after recovery gave HEAD {branch_after_recovery!r}"
        )

        # 4. What recovery cannot do: the repo created during the mistake
        # keeps its old branch name until renamed inside that repo.
        wrong_head_before_rename = output(
            ["git", "symbolic-ref", "--short", "HEAD"], fresh_wrong, env
        )
        assert wrong_head_before_rename == "master", (
            "recovery unexpectedly renamed the repo created during the mistake"
        )
        run(["git", "branch", "-m", "master", "main"], fresh_wrong, env)
        wrong_head_after_rename = output(
            ["git", "symbolic-ref", "--short", "HEAD"], fresh_wrong, env
        )
        assert wrong_head_after_rename == "main", (
            f"rename of the mistaken repo gave HEAD {wrong_head_after_rename!r}"
        )

        # 5. The fixture repo is untouched by the global config exercise.
        assert output(["git", "rev-parse", "main"], repo, env) == commits["C"]
        assert output(["git", "rev-parse", "topic"], repo, env) == commits["B"]
        assert output(["git", "branch", "--show-current"], repo, env) == "main"
        assert output(["git", "status", "--porcelain=v1"], repo, env) == ""
        assert (repo / "notes.txt").read_text(encoding="utf-8") == "alpha\n"
        assert (repo / "todo.txt").read_text(encoding="utf-8") == "one\n"
        assert refs(repo, env, "refs/heads/") == [
            f"refs/heads/main {commits['C']}",
            f"refs/heads/topic {commits['B']}",
        ]

        # 6. The real ~/.gitconfig is untouched.
        real_after_exists, real_after_bytes = real_gitconfig_snapshot()
        assert (real_after_exists, real_after_bytes) == (
            real_before_exists,
            real_before_bytes,
        ), "the real ~/.gitconfig changed during the check"
        temp_global_text = temp_global.read_text(encoding="utf-8")

        actual = {
            "commit_ids": commits,
            "temp_global_config_file": "file://<temporary>/global-gitconfig",
            "temp_global_config_contents": temp_global_text,
            "global_value_after_set": "main",
            "global_value_after_mistake": "master",
            "get_after_unset_returncode": get_after_unset.returncode,
            "global_value_after_recovery": value_after_recovery,
            "fresh_init_branch_with_main_set": branch_with_main,
            "fresh_init_branch_after_mistake": branch_after_mistake,
            "fresh_init_branch_after_recovery": branch_after_recovery,
            "repo_created_during_mistake_head_before_rename": wrong_head_before_rename,
            "repo_created_during_mistake_head_after_rename": wrong_head_after_rename,
            "fixture_main": commits["C"],
            "fixture_topic": commits["B"],
            "fixture_status_clean": True,
            "real_global_gitconfig_existed_before": real_before_exists,
            "real_global_gitconfig_existed_after": real_after_exists,
            "real_global_gitconfig_untouched": (
                (real_after_exists, real_after_bytes)
                == (real_before_exists, real_before_bytes)
            ),
            "assertions": {
                "fresh_init_creates_main_when_set": branch_with_main == "main",
                "fresh_init_creates_master_after_mistake": branch_after_mistake
                == "master",
                "unset_removes_key": get_after_unset.returncode == 1,
                "recovery_restores_main_for_fresh_inits": (
                    value_after_recovery == "main"
                    and branch_after_recovery == "main"
                ),
                "mistaken_repo_keeps_old_branch_until_renamed": (
                    wrong_head_before_rename == "master"
                    and wrong_head_after_rename == "main"
                ),
                "fixture_branches_and_files_unchanged": True,
                "real_global_gitconfig_untouched": (
                    (real_after_exists, real_after_bytes)
                    == (real_before_exists, real_before_bytes)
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
        "PASS: fresh git init creates main; mistake to master recovered by "
        "unset/re-set to main; real ~/.gitconfig untouched"
    )


if __name__ == "__main__":
    main()
