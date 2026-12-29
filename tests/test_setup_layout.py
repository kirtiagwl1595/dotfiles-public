"""`repo_setup.py layout`: the folder rules of claude/LAYOUT-RULES.md, checked in an existing repo (D47)."""

import re

import pytest
from test_setup_docs import POSIX, commit, git, note, repo, script, status_of

__all__ = ["repo"]  # the fixture

AGENTS = """# case

## Layout
- `src/` the code.

## Read when you need it
- `evals/CONTEXT.md`: before you run the evals.
- `docs/backlog.md`: before you plan.
"""
CONTEXT = """# evals: score the answers

## Inputs
- Reference (every run): `cases.jsonl`
- Working (this run): `../collect/output/pages.json`

## Process
1. Run `make evals`.

## Outputs
- `output/score.json`: one line for each case.

## Check
The owner reads the score.
"""
INDEX = """# Map: what else changes

| If you change | Open |
|---|---|
| the graph | [graph.md](graph.md) |
"""
CARD = """# Graph

Files: `src/graph.py` (`load`, `Graph`)

## Also changes
- `src/chat.py` (`answer`): it reads the graph (D2).

## Does not change
- `src/pack.py`: it only prints.
"""
GOOD = {
    "AGENTS.md": AGENTS,
    "CLAUDE.md": "@AGENTS.md\n",
    "docs/backlog.md": "# Backlog\n",
    "evals/CONTEXT.md": CONTEXT,
    "evals/cases.jsonl": "{}\n",
    "src/graph.py": "class Graph: ...\ndef load(): ...\n",
    "src/chat.py": "def answer(): ...\n",
    "src/pack.py": "x = 1\n",
    "docs/map/README.md": INDEX,
    "docs/map/graph.md": CARD,
}


def layout(repo, *args):
    """({file: faults}, {file: hints}, {name: reason of an accepted fault}) as the command prints them."""
    result = script("repo_setup.py", "layout", repo, *args)
    assert result.returncode == 0, result.stderr
    found = {"!": {}, "~": {}, "=": {}}
    for line in result.stdout.splitlines()[1:]:  # the first line names the branch
        if line.startswith("  ✓"):
            continue
        mark, name, why = re.fullmatch(r"  ([!~=]) ([^:]+): (.+)", line).groups()
        found[mark].setdefault(name, []).append(why)
    return found["!"], found["~"], found["="]


def faults(repo, *args):
    return layout(repo, *args)[0]


def test_a_repo_in_order_has_no_fault_and_no_hint(repo):
    commit(repo, GOOD)
    assert layout(repo) == ({}, {}, {})
    assert "✓" in script("repo_setup.py", "layout", repo).stdout


def test_the_check_changes_nothing_and_reads_commits(repo):
    commit(repo, GOOD)
    (repo / "AGENTS.md").write_text("x\n" * 99, encoding="utf-8")
    before = status_of(repo)
    assert faults(repo / "src") == {}
    assert status_of(repo) == before


def test_no_agents_md_is_one_fault(repo):
    commit(repo, {"CLAUDE.md": "# rules\n"})
    assert faults(repo) == {"AGENTS.md": ["missing"]}


@pytest.mark.parametrize("extra, bad", [(0, False), (1, True)])
def test_the_entry_file_has_a_limit(repo, extra, bad):
    lines = AGENTS.count("\n")
    text = AGENTS + "- x\n" * (60 - lines + extra)
    commit(repo, GOOD | {"AGENTS.md": text})
    assert bool(faults(repo)) == bad


@pytest.mark.parametrize(
    "line, bad",
    [
        ("- `lib/` old code.", "lib/"),
        ("Run `src/gone.py`.", "src/gone.py"),
        ("See `docs/old/` first.", "docs/old/"),
        ("- `private/` never in Git.", None),  # ignored: it is on the disk only
        ("- `src/new.py` Planned (M2).", None),
        ("- The `jobs/` of a company.", None),  # a name inside another folder
        ("Push to `origin/main`, read `text/html`.", None),
        ("Use `~/x/y.md`, `src/*.py`, `src/<name>.py`, `$HOME/a.sh`.", None),
        ("Open `http://localhost:3000/a.html`.", None),
        ("The types are in `src/graph.py`.", None),
        ("Run `python src/graph.py --all`.", None),
    ],
)
def test_the_entry_file_names_paths_that_exist(repo, line, bad):
    commit(repo, GOOD | {".gitignore": "private/\n", "AGENTS.md": AGENTS + line + "\n"})
    want = {"AGENTS.md": [f"names `{bad}`, which does not exist"]} if bad else {}
    assert faults(repo) == want


@pytest.mark.parametrize("part", ["Inputs", "Process", "Outputs", "Check"])
def test_a_context_file_has_its_4_parts(repo, part):
    text = re.sub(rf"## {part}\n(?:(?!## ).*\n)*", "", CONTEXT)
    commit(repo, GOOD | {"evals/CONTEXT.md": text})
    assert faults(repo) == {"evals/CONTEXT.md": [f"no text under `## {part}`"]}


def test_a_heading_with_no_text_is_no_part(repo):
    text = CONTEXT.replace("The owner reads the score.\n", "")
    commit(repo, GOOD | {"evals/CONTEXT.md": text})
    assert faults(repo) == {"evals/CONTEXT.md": ["no text under `## Check`"]}


@pytest.mark.parametrize(
    "path, bad",
    [
        ("cases.jsonl", False),
        ("evals/cases.jsonl", False),  # from the root
        ("../src/graph.py", False),
        ("../src/", False),
        ("gone.jsonl", True),
        ("../../../etc/passwd", True),  # it leaves the repo
    ],
)
def test_a_reference_input_exists(repo, path, bad):
    text = CONTEXT.replace("`cases.jsonl`", f"`{path}`")
    commit(repo, GOOD | {"evals/CONTEXT.md": text})
    want = {"evals/CONTEXT.md": [f"input `{path}` does not exist"]} if bad else {}
    assert faults(repo) == want


def test_a_context_file_needs_a_route(repo):
    text = AGENTS.replace("- `evals/CONTEXT.md`: before you run the evals.\n", "")
    commit(repo, GOOD | {"AGENTS.md": text})
    assert faults(repo) == {"evals/CONTEXT.md": ["not named in AGENTS.md"]}


@pytest.mark.parametrize(
    "name", ["CONTEXT.md", "templates/CONTEXT.md", "tests/fixtures/a/CONTEXT.md"]
)
def test_a_context_file_with_another_job_is_left_alone(repo, name):
    commit(repo, GOOD | {name: "# Words of this domain\n"})
    assert faults(repo) == {}


def test_a_code_folder_has_no_number(repo):
    commit(repo, GOOD | {"src/01_load/__init__.py": "", "runs/01_load/a.txt": "x\n"})
    (found,) = faults(repo).items()
    assert found[0] == "src/01_load/" and "import" in found[1][0]


@pytest.mark.parametrize(
    "old, new, bad",
    [
        ("`src/chat.py` (`answer`)", "`src/gone.py`", "`src/gone.py` does not exist"),
        ("(`load`, `Graph`)", "(`load`, `Gone`)", "`Gone` is not in `src/graph.py`"),
        ("Files: `src/graph.py` (`load`, `Graph`)\n", "", "no `Files:` line"),
        ("## Also changes\n", "", "no text under `## Also changes`"),
        (
            "- `src/pack.py`: it only prints.\n",
            "",
            "no text under `## Does not change`",
        ),
    ],
    ids=["file", "name", "files-line", "also", "not"],
)
def test_a_card_that_no_longer_fits_the_code_fails(repo, old, new, bad):
    assert old in CARD
    commit(repo, GOOD | {"docs/map/graph.md": CARD.replace(old, new)})
    assert bad in faults(repo)["docs/map/graph.md"]


def test_the_index_and_the_cards_name_each_other(repo):
    commit(repo, GOOD | {"docs/map/chat.md": CARD})
    assert faults(repo) == {"docs/map/chat.md": ["not linked in docs/map/README.md"]}
    git(repo, "rm", "-q", "docs/map/chat.md", "docs/map/graph.md")
    commit(repo)
    assert faults(repo) == {
        "docs/map/README.md": ["links `graph.md`, which does not exist"]
    }


def test_cards_without_an_index_are_a_fault(repo):
    commit(repo, {k: v for k, v in GOOD.items() if k != "docs/map/README.md"})
    assert faults(repo) == {"docs/map/README.md": ["missing, but there are cards"]}


def test_a_repo_without_a_map_is_in_order(repo):
    """The map is optional."""
    commit(repo, {k: v for k, v in GOOD.items() if "docs/map" not in k})
    assert layout(repo) == ({}, {}, {})


def test_a_file_newer_than_its_card_gives_a_hint(repo):
    commit(repo, GOOD)
    commit(repo, {"src/pack.py": "x = 2\n"})  # not under "Files"
    assert layout(repo)[1] == {}
    commit(repo, {"src/graph.py": GOOD["src/graph.py"] + "y = 1\n"})
    bad, hints, _ = layout(repo)
    assert bad == {} and "src/graph.py" in hints["docs/map/graph.md"][0]
    commit(repo, {"docs/map/graph.md": CARD + "\n"})
    assert layout(repo)[1] == {}


def test_an_exception_needs_the_name_and_a_reason(repo):
    long = {"AGENTS.md": AGENTS + "- x\n" * 60}
    no_map = {k: v for k, v in GOOD.items() if "docs/map" not in k}
    heading = "# Docs map\n\n## Layout exceptions\n"
    commit(repo, no_map | long | {"docs/README.md": heading + "- `AGENTS.md`:\n"})
    assert set(faults(repo)) == {"AGENTS.md"}
    text = heading + "- `AGENTS.md`: each command has a safety rule.\n"
    commit(repo, {"docs/README.md": text})
    bad, _, accepted = layout(repo)
    assert bad == {} and "safety rule" in accepted["AGENTS.md"][0]
    # It covers this one fault, not the next one
    commit(repo, {"AGENTS.md": AGENTS + "- x\n" * 60 + "Run `src/gone.py`.\n"})
    assert faults(repo) == {"AGENTS.md": ["names `src/gone.py`, which does not exist"]}


@pytest.mark.parametrize(
    "config, bad",
    [
        ("- id: no-data-files\n  files: '^data/'\n", True),
        ("- id: no-data-files\n  files: '(^|/)output/'\n", False),
        ("- id: gitleaks\n", False),
    ],
    ids=["old-check", "new-check", "not-private"],
)
def test_a_private_repo_blocks_run_output(repo, config, bad):
    commit(repo, GOOD | {".pre-commit-config.yaml": config})
    assert (".pre-commit-config.yaml" in faults(repo)) == bad


def test_a_named_ref_is_read(repo):
    commit(repo, GOOD)
    git(repo, "switch", "-qc", "feature/x")
    commit(repo, {"AGENTS.md": AGENTS + "Run `src/gone.py`.\n"})
    git(repo, "switch", "-q", "main")
    assert faults(repo) == {}
    assert set(faults(repo, "--ref=feature/x")) == {"AGENTS.md"}
    named = script("repo_setup.py", "layout", repo, "--ref=feature/x").stdout
    assert named.splitlines()[0].endswith(" feature/x")
    result = script("repo_setup.py", "layout", repo, "--ref=nope")
    assert result.returncode == 2 and "nope" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_fix_on_the_setup_branch_counts(repo):
    commit(repo, {"CLAUDE.md": "x\n"})
    git(repo, "switch", "-qc", "chore/claude-forward")
    commit(repo, GOOD)
    git(repo, "switch", "-q", "main")
    assert faults(repo) == {}
    commit(repo, {"app.txt": "new\n"})  # the 2 branches have diverged
    assert faults(repo) == {}


def test_plan_names_the_faults_but_not_a_missing_map(repo):
    commit(repo, {k: v for k, v in GOOD.items() if "docs/map" not in k})
    assert "layout" not in note(repo)
    commit(repo, {"AGENTS.md": AGENTS + "Run `src/gone.py` and `src/no.py`.\n"})
    assert "2 layout faults" in note(repo)


def test_a_missing_agents_md_is_named_once_by_plan(repo):
    commit(repo, {"docs/backlog.md": "x\n"})
    assert "layout" not in note(repo) and "AGENTS.md" in note(repo)


@pytest.mark.parametrize("make", [False, True], ids=["no-repo", "no-commit"])
def test_nothing_to_read_is_a_message_and_exit_2(repo, tmp_path, make):
    target = repo if make else tmp_path / "nothing"
    result = script("repo_setup.py", "layout", target)
    assert result.returncode == 2
    assert result.stderr and "Traceback" not in result.stderr


@POSIX
@pytest.mark.parametrize("name", ["AGENTS.md", ".gitignore"])
def test_the_check_runs_no_program_that_the_git_config_names(repo, tmp_path, name):
    """A partial clone fetches a missing file with a command from .git/config."""
    agents = AGENTS + "- `private/` never in Git.\n"
    commit(repo, GOOD | {"AGENTS.md": agents, ".gitignore": "private/\n"})
    git(repo, "config", "uploadpack.allowFilter", "true")
    clone = tmp_path / "clones/case"
    clone.parent.mkdir()
    source = ["-o", "disk", "--filter=blob:none", f"file://{repo}"]
    git(tmp_path, "clone", "-q", *source, str(clone))
    git(clone, "remote", "add", "origin", "https://github.com/me/case.git")
    commit(repo, {name: (repo / name).read_text(encoding="utf-8") + "\n"})
    git(clone, "fetch", "-q", "disk")  # brings the commit, not the new text
    git(clone, "update-ref", "refs/remotes/origin/main", "refs/remotes/disk/main")
    ran, fetch = tmp_path / "ran", tmp_path / "fetch.sh"
    fetch.write_text(f"#!/bin/sh\ntouch '{ran}'\nexit 1\n", encoding="utf-8")
    fetch.chmod(0o755)
    git(clone, "config", "remote.disk.uploadpack", str(fetch))
    result = script("repo_setup.py", "layout", clone)
    assert not ran.exists()
    assert result.returncode == 2 and name in result.stderr
    assert "Traceback" not in result.stderr


# ── Team repos ──────────────────────────────────────────────────────────────
@pytest.fixture
def team(repo):
    commit(repo, {k: v for k, v in GOOD.items() if "docs/map" not in k})
    git(repo, "remote", "add", "origin", "https://github.com/acme/case.git")
    return repo


def test_a_team_repo_is_named_and_its_own_map_is_read_from_the_disk(team):
    result = script("repo_setup.py", "layout", team)
    assert "team repo of acme" in result.stdout.splitlines()[0]
    (team / ".claude/map").mkdir(parents=True)
    (team / ".claude/map/README.md").write_text(INDEX, encoding="utf-8")
    (team / ".claude/map/graph.md").write_text(CARD, encoding="utf-8")
    assert layout(team)[:2] == ({}, {})
    (team / ".claude/map/graph.md").write_text(
        CARD.replace("`Graph`", "`Gone`"), encoding="utf-8"
    )
    assert faults(team) == {".claude/map/graph.md": ["`Gone` is not in `src/graph.py`"]}


@pytest.mark.parametrize("command", ["layout", "docs", "team"])
def test_a_team_repo_stays_one_when_the_bulk_run_takes_all(team, monkeypatch, command):
    """SAFE_LEAN_REPOS_ALL=1 is for plan and apply. These commands decide what is shared."""
    monkeypatch.setenv("SAFE_LEAN_REPOS_ALL", "1")
    assert "acme" in script("repo_setup.py", command, team).stdout


def test_a_nested_ignore_file_counts(repo):
    text = AGENTS + "- `data/private/x.csv` is on the disk only.\n"
    commit(repo, GOOD | {"AGENTS.md": text, "data/private/.gitignore": "x.csv\n"})
    assert faults(repo) == {}
