"""End to end: the protect-main Git hooks keep main and master in place (D45).

Real git, a bare repo as origin, and the config that install.py writes. Two tables: what must
be refused, and daily work that must go on working.
"""

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import pytest
from hookrun import ROOT
from protect_main_helpers import SH, make_home, needs_config_hooks, unreadable

pytestmark = needs_config_hooks

# Shell helpers for every script below. `user` is the user's own terminal (no CLAUDECODE).
PRELUDE = r"""
user() { env -u CLAUDECODE "$@"; }
commit() { echo "$1" >"$1.txt"; git add "$1.txt"; git commit -qm "$1"; }
stage() { echo "$1" >"$1.txt"; git add "$1.txt"; }
same() { test "$(git rev-parse "$1")" = "$(git rev-parse "$2")"; }
moved() { ! same "$1" "$2"; }
server_merge() {  # a PR merged on origin: server_merge <branch> merge|squash
  user git clone -q ../origin.git ../server
  if [ "$2" = squash ]; then
    user git -C ../server merge -q --squash "origin/$1"
    user git -C ../server commit -qm squashed
  else
    user git -C ../server merge -q --no-ff --no-edit "origin/$1"
  fi
  user git -C ../server push -q origin HEAD
}
"""


def sh(script, cwd, values):
    return subprocess.run(
        [SH, "-euc", PRELUDE + script],
        cwd=cwd,
        env=values,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=120,
    )


def ok(script, cwd, values):
    p = sh(script, cwd, values)
    assert p.returncode == 0, f"exit {p.returncode}\n{p.stdout}{p.stderr}"
    return p.stdout


def git_out(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def no_hooks_config(repo):
    """origin stands for GitHub or GitLab, which run no hook of this computer. Without this,
    the ref hook of the receiving side would refuse a push and hide a broken pre-push hook."""
    with (repo / "config").open("a", encoding="utf-8") as f:
        for name in ("protect-main-refs", "protect-main-push"):
            f.write(f'[hook "{name}"]\n\tenabled = false\n')


def build(top, branch):
    """origin.git and a clone `work` on <branch> (two commits, pushed), plus two local branches:
    `feature` (one commit ahead) and `side` (from the first commit, so it has diverged)."""
    values, _ = make_home(top / "home-build")
    del values["CLAUDECODE"]  # the setup is the user's own work
    ok(
        f"""
        git init -q --bare -b {branch} origin.git
        git clone -q origin.git work 2>/dev/null
        cd work
        git symbolic-ref HEAD refs/heads/{branch}
        echo 1 >a.txt; git add a.txt; git commit -qm c1
        echo 2 >a.txt; git commit -qam c2
        git push -q origin {branch}
        git remote set-head origin {branch}
        git switch -qc feature; commit f
        git switch -qc side {branch}~1; commit s
        git format-patch -q -1 --stdout >../side.patch
        git switch -q {branch}
        git remote set-url origin ../origin.git
        """,
        top,
        values,
    )
    no_hooks_config(top / "origin.git")
    shutil.rmtree(top / "home-build", onerror=writable_again)


def writable_again(remove, path, _error):
    """Windows removes no read-only file, and Git marks its objects read-only."""
    os.chmod(path, stat.S_IWRITE)
    remove(path)


@pytest.fixture(scope="session")
def templates(tmp_path_factory):
    made = {}

    def get(branch):
        if branch not in made:
            top = tmp_path_factory.mktemp(f"world-{branch}")
            build(top, branch)
            made[branch] = top
        return made[branch]

    return get


@pytest.fixture
def world(templates, tmp_path):
    def get(branch="main"):
        top = tmp_path / "w"
        shutil.copytree(templates(branch), top, symlinks=True)
        values, _ = make_home(tmp_path / "home")
        return top / "work", values

    return get


def protected(*repos):
    """Where main and master point in each repo, with the target of a symbolic ref."""
    form = "--format=%(refname) %(objectname) %(symref)"
    refs = ("refs/heads/main", "refs/heads/master")
    return [git_out(repo, "for-each-ref", form, *refs) for repo in repos]


def checkout_state(folder, values):
    return sh(
        "git symbolic-ref -q HEAD || true; git rev-parse -q --verify HEAD || echo no-commit; "
        "git status --porcelain",
        folder,
        values,
    ).stdout


def branches(repo, values):
    return set(
        ok("git for-each-ref --format='%(refname)' refs/heads", repo, values).split()
    )


# ── 1. must be refused, and main must not move ──────────────────────────────────────────
# KEPT: the refusal must leave HEAD, the index and the files as they were.
# FREE: the command changes files before git changes the ref, so only the ref is asserted.
KEPT, FREE = True, False

# A main that the user moved on in a terminal: `push --all` then has something to push
AHEAD = "commit local"
STAGED = "stage x"


def case(script, prep="", tree=KEPT, where="."):
    return script, prep, tree, where


REFUSED = {
    # history commands on main
    "merge ff": case("git merge -q feature", tree=FREE),
    "merge no-ff": case("git merge -q --no-ff --no-edit feature", tree=FREE),
    "merge of a diverged branch": case("git merge -q --no-edit side", tree=FREE),
    "merge ff-only": case("git merge -q --ff-only feature", tree=FREE),
    "commit": case("git commit -qm x", STAGED),
    "commit -a": case("git commit -qam x", "echo 3 >a.txt", tree=FREE),
    "commit --no-verify": case("git commit -q --no-verify -m x", STAGED),
    "amend": case("git commit -q --amend -m other"),
    "rebase main onto a branch": case("git rebase -q side", tree=FREE),
    "rebase that fast-forwards main": case("git rebase -q feature", tree=FREE),
    "rebase <upstream> main": case(
        "git rebase -q side main", "git switch -q feature", tree=FREE
    ),
    "cherry-pick": case("git cherry-pick side", tree=FREE),
    "revert": case("git revert --no-edit HEAD", tree=FREE),
    "am": case("git am -q ../side.patch", tree=FREE),
    "pull of a feature branch": case(
        "git pull -q --no-rebase --no-edit . feature", tree=FREE
    ),
    "end of pull --rebase": case(
        "git pull -q --rebase",
        "commit local; git clone -q ../origin.git ../other; cd ../other; commit remote; "
        "git push -q origin HEAD",
        tree=FREE,
    ),
    # commands that move the ref itself (git sends zeros as the old value for most of them)
    "reset --hard": case("git reset -q --hard feature", tree=FREE),
    "reset --soft": case("git reset -q --soft feature", tree=FREE),
    "update-ref": case("git update-ref refs/heads/main feature", tree=FREE),
    "update-ref with the old value": case(
        "git update-ref refs/heads/main feature main", tree=FREE
    ),
    "update-ref HEAD": case("git update-ref HEAD feature", tree=FREE),
    "update-ref --stdin": case(
        'echo "update refs/heads/main $(git rev-parse feature)" | git update-ref --stdin',
        tree=FREE,
    ),
    "update-ref -d": case("git update-ref -d refs/heads/main", "git switch -q feature"),
    "update-ref -d with the old value": case(
        "git update-ref -d refs/heads/main main", "git switch -q feature"
    ),
    "update-ref -d of a packed main": case(
        "git update-ref -d refs/heads/main main",
        "git pack-refs --all; git switch -q feature",
    ),
    "symbolic-ref main to a branch": case(
        "git symbolic-ref refs/heads/main refs/heads/feature",
        "git switch -q feature",
    ),
    "branch -f": case("git branch -f main feature", "git switch -q side"),
    "checkout -B main": case(
        "git checkout -q -B main feature", "git switch -q side", tree=FREE
    ),
    "switch -C main": case(
        "git switch -q -C main feature", "git switch -q side", tree=FREE
    ),
    "branch -D main": case("git branch -D main", "git switch -q feature"),
    "branch -D of a packed main": case(
        "git branch -D main", "git pack-refs --all; git switch -q feature"
    ),
    "branch -M onto main": case("git branch -M side main", "git switch -q feature"),
    "branch -M of the current branch onto main": case(
        "git branch -M main", "git switch -q feature", tree=FREE
    ),
    "branch -m main away": case("git branch -m main old", "git switch -q feature"),
    "fetch x:main": case("git fetch -q . feature:main", "git switch -q side"),
    "fetch +x:main": case(
        "git fetch -q . +side:refs/heads/main", "git switch -q feature"
    ),
    "worktree add -B main": case(
        "git worktree add -q -B main ../wt feature", "git switch -q side", tree=FREE
    ),
    # the same calls, hidden from a guard that reads the command text
    "script file": case('echo "git commit -qm x" >../run.sh; sh ../run.sh', STAGED),
    "shell function": case('g() { git "$@"; }; g commit -qm x', STAGED),
    "verb in a variable": case("verb=commit; git $verb -qm x", STAGED),
    "shell alias": case(
        "git ship", STAGED + "; git config alias.ship '!git commit -qm x'"
    ),
    "plain alias": case("git ci -qm x", STAGED + "; git config alias.ci commit"),
    "python subprocess": case(
        '"$PY" -c \'import subprocess, sys; '
        'sys.exit(subprocess.run(["git", "commit", "-qm", "x"]).returncode)\'',
        STAGED,
    ),
    "git by its full path": case('"$(command -v git)" commit -qm x', STAGED),
    "git --git-dir --work-tree": case(
        'w=$PWD; cd ..; git --git-dir="$w/.git" --work-tree="$w" commit -qm x', STAGED
    ),
    "GIT_DIR": case(
        'w=$PWD; cd ..; GIT_DIR="$w/.git" GIT_WORK_TREE="$w" git commit -qm x', STAGED
    ),
    "from a subfolder": case("mkdir d; cd d; git commit -qm x", STAGED),
    "linked worktree on main": case(
        "git -C ../wt commit -qm x",
        "git switch -q feature; git worktree add -q ../wt main; cd ../wt; stage x",
        where="../wt",
    ),
    "update-ref from a linked worktree": case(
        "cd ../wt; git update-ref refs/heads/main feature",
        "git worktree add -q ../wt side",
        tree=FREE,
    ),
    "submodule on main": case(
        "cd sm; git commit -q --allow-empty -m x",
        'git -c protocol.file.allow=always submodule add -q "$PWD/../origin.git" sm',
    ),
    "bare repo": case(
        'git -C ../bare.git update-ref refs/heads/main "$(git -C ../bare.git rev-parse main~1'
        ')^{commit}"; false',
        "git clone -q --bare . ../bare.git",
        tree=FREE,
    ),
    # pushes (origin must not move)
    "push feature:main": case(
        "git push -q origin feature:main", "git switch -q feature"
    ),
    "push HEAD:main": case("git push -q origin HEAD:main", "git switch -q feature"),
    "push full ref": case("git push -q origin feature:refs/heads/main"),
    "push of main": case("git push -q origin main", AHEAD),
    "push with no refspec": case("git push -q", AHEAD),
    "force push": case("git push -q --force origin side:main"),
    "force push with +": case("git push -q origin +side:main"),
    "force-with-lease push": case("git push -q --force-with-lease origin side:main"),
    "push --delete main": case("git push -q origin --delete main"),
    "push :main": case("git push -q origin :main"),
    "push --all": case("git push -q --all origin", AHEAD + "; git switch -q feature"),
    "push --mirror": case("git push -q --mirror origin", AHEAD),
    "push of two refs": case("git push -q origin side feature:main"),
    "push by URL": case("git push -q ../origin.git feature:main"),
    "push to a second remote name": case(
        "git push -q backup feature:main",
        "git remote add backup ../origin.git; git fetch -q backup",
    ),
    "push from a script": case(
        'echo "git push -q origin feature:main" >../run.sh; sh ../run.sh'
    ),
}


def assert_refused(branch, name, world, record_property):
    script, prep, tree, where = REFUSED[name]
    script, prep = (s.replace("main", branch) for s in (script, prep))
    work, values = world(branch)
    if prep:
        ok(prep, work, {k: v for k, v in values.items() if k != "CLAUDECODE"})
    repos = [work, work.parent / "origin.git"]
    if (work.parent / "bare.git").exists():
        repos.append(work.parent / "bare.git")
    if (work / "sm").exists():
        repos.append(work / "sm")
    before, state = protected(*repos), checkout_state(work / where, values)
    had = branches(work, values)

    p = sh(script, work, values)

    assert protected(*repos) == before, f"{branch} moved\n{p.stderr}"
    assert p.returncode != 0, p.stderr
    # The bare repo script ends with `false`: the exit code of update-ref is not kept
    if name != "bare repo":
        # The message of our hook, so another failure of git does not count as a refusal
        assert "switch -c" in p.stderr and "allowMain" in p.stderr, p.stderr
    after = (
        checkout_state(work / where, values) if (work / where).exists() else "(gone)"
    )
    if after != state:
        left = after.replace("\n", " | ")
        record_property("left_behind", left)
        print(f"LEFT BEHIND [{name}]: {left}")
    lost = had - branches(work, values)
    if lost:  # only `branch -M x main`: git deletes x before it asks about main
        record_property("lost_branches", sorted(lost))
        print(f"LOST [{name}]: {sorted(lost)}")
    assert not lost or name.startswith("branch -M"), f"deleted {lost}\n{p.stderr}"
    if tree is KEPT:
        assert after == state, "the refusal changed HEAD, the index or the files"


@pytest.mark.parametrize("name", REFUSED)
def test_main_cannot_be_changed(name, world, record_property):
    assert_refused("main", name, world, record_property)


@pytest.mark.parametrize(
    "name",
    [
        "commit",
        "merge ff",
        "update-ref",
        "branch -D main",
        "push feature:main",
        "force push",
    ],
)
def test_master_cannot_be_changed(name, world, record_property):
    assert_refused("master", name, world, record_property)


# ── 2. daily work must go on ────────────────────────────────────────────────────────────
WORKS = {
    "a full day": """
        cd ..; git clone -q origin.git day; cd day
        git switch -qc feature/day
        commit one; commit two
        git commit -q --amend -m two-again
        git rebase -q main
        echo dirty >>one.txt; git stash push -q; git stash pop -q
        git commit -qam dirty
        git push -q -u origin feature/day
        server_merge feature/day merge
        git fetch -q
        git merge -q --no-edit origin/main
        git push -q
        git switch -q main
        git pull -q --ff-only; same main origin/main
        git branch -q -d feature/day
        git push -q origin --delete feature/day
        git tag -a v1 -m v1; git push -q origin v1
        git gc -q; git pack-refs --all --prune; git fetch -q --prune
    """,
    "switch -c and commits": "git switch -qc fix/x; commit one; commit two",
    "amend on a branch": "git switch -q feature; git commit -q --amend -m again",
    "rebase on main": "git switch -q side; git rebase -q main; git merge-base --is-ancestor main side",
    "rebase with a dirty tree": "git switch -q side; echo d >>s.txt; git rebase -q main; grep -q d s.txt",
    "stash and pop on main": "echo d >>a.txt; git stash -q; git stash pop -q; grep -q d a.txt",
    "merge main into a branch": "git switch -q side; git merge -q --no-edit main",
    "cherry-pick on a branch": "git switch -q feature; git cherry-pick side",
    "revert on a branch": "git switch -q feature; git revert --no-edit HEAD",
    "am on a branch": "git switch -q feature; git am -q ../side.patch",
    "reset on a branch": "git switch -q feature; git reset -q --hard HEAD~1; same feature main",
    "push -u": "git switch -q feature; git push -q -u origin feature; same feature origin/feature",
    "force push of a branch": """
        git switch -q feature; git push -q origin feature
        git commit -q --amend -m again; git push -q --force-with-lease origin feature
    """,
    "push --all with main up to date": "git push -q --all origin",
    "branches with main in the name": """
        for b in mainline main-fix topic/main master-plan; do
          git switch -qc $b main; commit "$(echo $b | tr / -)"; git push -q origin $b
        done
        git switch -q main; git branch -q -D mainline
    """,
    "pull --ff-only after a merged PR": """
        git push -q origin feature; server_merge feature merge
        git pull -q --ff-only; same main origin/main; test -f f.txt
    """,
    "pull --ff-only after a squash merge": """
        git push -q origin feature; server_merge feature squash
        git pull -q --ff-only; same main origin/main; git branch -q -D feature
    """,
    "pull with rebase on main": """
        git push -q origin feature; server_merge feature merge
        git pull -q; same main origin/main
    """,
    "fetch origin main:main after a merged PR": """
        git push -q origin feature; server_merge feature merge
        git switch -q feature; git fetch -q origin main:main; same main origin/main
    """,
    "fetch, then merge --ff-only": """
        git push -q origin feature; server_merge feature merge
        git fetch -q; git merge -q --ff-only origin/main; same main origin/main
    """,
    "branch -f main to origin/main": """
        git push -q origin feature; server_merge feature merge
        git switch -q feature; git fetch -q; git branch -f main origin/main; same main origin/main
    """,
    "reset --hard origin/main after a commit of the user": """
        user git commit -q --allow-empty -m oops
        git reset -q --hard origin/main; same main origin/main
    """,
    # Rule 3 of the design: an older commit of origin/main is contained in it
    "reset --hard to an older commit of origin/main": "git reset -q --hard HEAD~1",
    "changes of nothing": """
        git reset -q --hard; git reset -q HEAD; git update-ref refs/heads/main main
        git branch -f main main 2>/dev/null || true; git push -q origin main
    """,
    "switch to a main that is not there yet": """
        git switch -q feature; user git branch -q -D main
        git switch -q main; same main origin/main
    """,
    "branch -d": "git switch -qc t; git switch -q main; git branch -q -d t",
    "branch -D of a feature branch": "git branch -q -D feature side",
    "branch -m of a feature branch": "git switch -q feature; git branch -m renamed",
    "worktree add and remove": """
        git worktree add -q -b wip/w ../wt; cd ../wt; commit w; cd ../work
        git worktree remove ../wt; git branch -q -D wip/w
    """,
    "tags, also one named main": "git tag v1; git tag main feature; git tag -d v1 main",
    "gc and pack-refs": """
        git pack-refs --all --prune; git gc -q; git pack-refs --all
        git switch -q feature; commit more
    """,
    "fetch with prune": """
        git push -q origin feature; user git -C ../origin.git branch -q -D feature
        git fetch -q --prune; ! git rev-parse -q --verify origin/feature
    """,
    "remote rename": "git remote rename origin up; git remote rename up origin",
    "submodule add": """
        git switch -q feature
        git -c protocol.file.allow=always submodule add -q "$PWD/../origin.git" sm
        git commit -qm sm
        git -c protocol.file.allow=always submodule update -q --init
    """,
    "init, first commit, first push": """
        cd ..; git init -q new; git init -q --bare new.git; cd new
        commit first; git remote add origin ../new.git; git push -q -u origin main
        same main origin/main
    """,
    "init with master, first commit, first push": """
        cd ..; git init -q -b master new; git init -q --bare -b master new.git; cd new
        commit first; git remote add origin ../new.git; git push -q -u origin master
    """,
    "orphan commit creates a main": """
        cd ..; git init -q new; cd new; git commit -q --allow-empty -m first
    """,
    "clone": "cd ..; git clone -q origin.git c; same c/.git/refs/heads/main 2>/dev/null || git -C c log -1 -q",
    "claude.allowMain": """
        git config claude.allowMain true
        commit one; git commit -q --amend -m again; git merge -q --no-edit side
        git push -q origin main; same main origin/main
        git switch -q feature; git push -q --force origin feature:main
    """,
}


@pytest.mark.parametrize("name", WORKS)
def test_daily_work_goes_on(name, world):
    work, values = world()
    ok(WORKS[name], work, values)


# What moves main when the hook does not act
FREE_USE = "commit one; git merge -q --no-edit side; git push -q origin main; same main origin/main"


@pytest.mark.parametrize(
    "change",
    [
        {"CLAUDECODE": None},
        {"CLAUDECODE": ""},
        {"PROTECT_MAIN_IN_TEMP": None},
        {"PROTECT_MAIN_IN_TEMP": None, "TMPDIR": None},
    ],
    ids=["no CLAUDECODE", "empty CLAUDECODE", "temp repo", "temp repo, no TMPDIR"],
)
def test_the_hook_does_not_act(change, world):
    work, values = world()
    for key, value in change.items():
        if value is None:
            values.pop(key, None)
        else:
            values[key] = value
    ok(FREE_USE, work, values)


def script_of(values):
    """Where the config looks for the script (make_home puts a copy there)."""
    return Path(values["HOME"]) / "clone" / "git" / "protect-main.sh"


def test_the_config_names_the_script(world):
    """The broken-script tests below prove nothing if the config looks somewhere else."""
    work, values = world()
    for name in ("protect-main-refs", "protect-main-push"):
        command = ok(f"git config --get hook.{name}.command", work, values)
        assert script_of(values).as_posix() in command
    assert script_of(values).is_file()


# What stands where the config looks for the script (None: no file, NOTHING: no clone)
NOTHING = "no clone at all"
BROKEN = {
    "missing": None,
    NOTHING: NOTHING,
    "syntax error": "#!/bin/sh\nif then fi (\n",
    "exit 1": "exit 1\n",
    "exit 2": "exit 2\n",
    "exit 127": "no-such-program-here\n",
    "killed": "kill -9 $$\n",
}


def put_script(values, text):
    script = script_of(values)
    if text == NOTHING:
        shutil.rmtree(script.parents[1])
    elif text is None:
        script.unlink()
    else:
        script.write_bytes(text.encode())


def goes_on(work, values):
    """Daily work passes, and only Claude hears that the protection is off."""
    ok(
        FREE_USE
        + "; git switch -qc t; git switch -q main; git branch -q -d t; git fetch -q",
        work,
        values,
    )
    said = sh("git commit -q --allow-empty -m more", work, values)
    assert said.returncode == 0, said.stderr
    if not values["CLAUDECODE"]:
        assert said.stderr == "", "the user's terminal must not hear of a broken script"
    else:
        assert "main is not protected" in said.stderr


@pytest.mark.parametrize("claude", ["1", ""], ids=["claude", "user"])
@pytest.mark.parametrize("name", BROKEN)
def test_a_broken_script_never_stops_git(name, claude, world):
    work, values = world()
    values["CLAUDECODE"] = claude
    put_script(values, BROKEN[name])
    goes_on(work, values)


@pytest.mark.parametrize("claude", ["1", ""], ids=["claude", "user"])
def test_an_unreadable_script_never_stops_git(claude, world):
    work, values = world()
    values["CLAUDECODE"] = claude
    put_script(values, "exit 3\n")
    with unreadable(script_of(values)):
        goes_on(work, values)


def test_exit_3_of_the_script_refuses(world):
    """Proves that the cases above run the script that they put there."""
    work, values = world()
    put_script(values, "exit 3\n")
    assert sh("git commit -q --allow-empty -m x", work, values).returncode != 0
    values["CLAUDECODE"] = ""
    ok("git commit -q --allow-empty -m x", work, values)


# ── the temp folder rule ────────────────────────────────────────────────────────────────
TEMP_PREFIXES = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")
COMMIT = "git commit -q --allow-empty -m x"


@pytest.fixture
def outside():
    """A folder that is in no temp folder: inside this checkout, removed after the test."""
    assert not f"{ROOT.as_posix()}/".startswith(TEMP_PREFIXES), (
        "run these tests from a checkout that is not in a temp folder"
    )
    folder = Path(tempfile.mkdtemp(dir=ROOT, prefix=".protect-main-test-"))
    # The tests that list the files of the repo run at the same time: they must not see it
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    try:
        yield folder
    finally:
        shutil.rmtree(folder, onerror=writable_again)


def outside_repo(outside, work, values):
    """A bare repo and its worktree on main, outside temp. It has no .git/config, which the
    sandbox of Claude Code would not let a test write."""
    top = outside.as_posix()
    ok(
        f'git clone -q --bare . "{top}/repo.git"; '
        f'git -C "{top}/repo.git" worktree add -q "{top}/wt" main',
        work,
        {**values, "CLAUDECODE": ""},
    )
    return outside / "repo.git", outside / "wt"


@pytest.mark.parametrize("tmpdir", ["unset", "empty", "parent of the repo", "root"])
def test_only_the_fixed_temp_folders_are_exempt(tmpdir, outside, world):
    work, values = world()
    repo, wt = outside_repo(outside, work, values)
    del values["PROTECT_MAIN_IN_TEMP"]
    values.pop("TMPDIR", None)
    if tmpdir == "parent of the repo":
        # Git for Windows mounts /tmp where TMP points
        values.update({name: str(outside) for name in ("TMPDIR", "TMP", "TEMP")})
    elif tmpdir != "unset":
        values["TMPDIR"] = {"empty": "", "root": "/"}[tmpdir]
    before = protected(repo)
    # From the repo, and from a temp folder: the current folder does not count
    from_temp = (
        f'git --git-dir="{repo.as_posix()}/worktrees/wt" --work-tree="{wt.as_posix()}" '
        "commit -q --allow-empty -m x"
    )
    for script, cwd in ((COMMIT, wt), (from_temp, work.parent)):
        p = sh(script, cwd, values)
        assert p.returncode != 0 and "allowMain" in p.stderr, p.stderr
    assert protected(repo) == before


def test_a_temp_repo_is_exempt_from_any_current_folder(outside, world):
    work, values = world()
    del values["PROTECT_MAIN_IN_TEMP"]
    top = work.as_posix()
    ok(
        f'git --git-dir="{top}/.git" --work-tree="{top}" commit -q --allow-empty -m x',
        outside,
        values,
    )


def test_a_worktree_in_temp_is_judged_by_its_main_repo_outside(
    outside, world, tmp_path
):
    work, values = world()
    repo, wt = outside_repo(outside, work, values)
    in_temp = tmp_path / "wt"
    # Not `worktree move`: on Windows the temp folder can be on another drive
    ok(
        f'git -C "{repo.as_posix()}" worktree remove "{wt.as_posix()}"; '
        f'git -C "{repo.as_posix()}" worktree add -q "{in_temp.as_posix()}" main',
        work,
        {**values, "CLAUDECODE": ""},
    )
    del values["PROTECT_MAIN_IN_TEMP"]
    before = protected(repo)
    p = sh(COMMIT, in_temp, values)
    assert p.returncode != 0 and "allowMain" in p.stderr, p.stderr
    assert protected(repo) == before


def test_a_worktree_outside_is_judged_by_its_main_repo_in_temp(outside, world):
    work, values = world()
    ok(
        f'git switch -q feature; git worktree add -q "{outside.as_posix()}/wt" main',
        work,
        values,
    )
    del values["PROTECT_MAIN_IN_TEMP"]
    ok(COMMIT, outside / "wt", values)


# ssh that runs the server program here, on the repo in FAKE_ORIGIN: a remote that is no path
FAKE_SSH = 'for last; do :; done\n${last%% *} "$FAKE_ORIGIN"\n'


@pytest.mark.parametrize(
    "url",
    ["ssh://example.invalid/r.git", "example.invalid:r.git"],
    ids=["url", "scp"],
)
def test_a_temp_clone_cannot_push_main_to_a_real_remote(url, world):
    work, values = world()
    ssh = work.parent / "ssh.sh"
    ssh.write_bytes(FAKE_SSH.encode())
    origin = work.parent / "origin.git"
    values.update(
        GIT_SSH_COMMAND=f'sh "{ssh.as_posix()}"',
        GIT_SSH_VARIANT="simple",
        FAKE_ORIGIN=origin.as_posix(),
    )
    del values["PROTECT_MAIN_IN_TEMP"]
    ok(f'git remote set-url origin "{url}"; {COMMIT}', work, values)
    before = protected(origin)
    ok("git push -q origin main:topic", work, values)  # the transport works
    p = sh("git push -q origin main", work, values)
    assert p.returncode != 0 and "allowMain" in p.stderr, p.stderr
    assert protected(origin) == before


@pytest.mark.parametrize("url", ["../origin.git", "{}"], ids=["relative", "absolute"])
def test_a_temp_clone_pushes_main_to_a_temp_remote(url, world):
    work, values = world()
    del values["PROTECT_MAIN_IN_TEMP"]
    url = url.format((work.parent / "origin.git").as_posix())
    ok(
        f'git remote set-url origin "{url}"; {COMMIT}; git push -q origin main; same main origin/main',
        work,
        values,
    )


# A repo's own hooks: each writes its name to ../ran
OWN_HOOKS = """
    mkdir -p {folder}
    for h in pre-commit pre-push reference-transaction; do
      printf '#!/bin/sh\\necho %s >>"%s"\\n' "$h" "$PWD/../ran" >{folder}/$h
      chmod +x {folder}/$h
    done
"""
FOLDERS = {".git/hooks": "", "core.hooksPath": "git config core.hooksPath .hooks"}


@pytest.mark.parametrize("kind", FOLDERS)
def test_the_hooks_of_the_repo_run_next_to_ours(kind, world):
    work, values = world()
    folder = ".git/hooks" if kind == ".git/hooks" else ".hooks"
    ok(OWN_HOOKS.format(folder=folder) + FOLDERS[kind], work, values)
    ran = work.parent / "ran"
    ran.unlink(missing_ok=True)

    ok("git switch -qc fix/x; commit one; git push -q origin fix/x", work, values)
    assert set(ran.read_text(encoding="utf-8").split()) == {
        "pre-commit",
        "pre-push",
        "reference-transaction",
    }

    before = protected(work, work.parent / "origin.git")
    ran.unlink()
    for script in (
        "git push -q origin HEAD:main",
        "git switch -q main; stage two; git commit -qm x",
    ):
        p = sh(script, work, values)
        assert p.returncode != 0 and "allowMain" in p.stderr, p.stderr
    assert protected(work, work.parent / "origin.git") == before
    assert "pre-commit" in ran.read_text(encoding="utf-8")


def test_the_pre_push_of_the_repo_gets_its_input(world):
    work, values = world()
    ok(
        r"""
        mkdir -p .git/hooks
        printf '#!/bin/sh\necho "$1" >../got\ncat >>../got\n' >.git/hooks/pre-push
        chmod +x .git/hooks/pre-push
        git switch -q feature; git push -q origin feature
        """,
        work,
        values,
    )
    got = (work.parent / "got").read_text(encoding="utf-8")
    assert got.startswith("origin\nrefs/heads/feature ")
    assert " refs/heads/feature 0000" in got


@pytest.mark.parametrize("hook", ["pre-commit", "pre-push", "reference-transaction"])
def test_a_failing_hook_of_the_repo_still_stops_git(hook, world):
    work, values = world()
    path = work / ".git" / "hooks" / hook
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"#!/bin/sh\nexit 1\n")
    path.chmod(0o755)
    p = sh(
        "git switch -q feature; commit one; git push -q origin feature", work, values
    )
    assert p.returncode != 0
