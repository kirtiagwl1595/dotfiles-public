"""CI can split the tests over jobs (TEST_SHARD). No test may get lost on the way."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEST_YML = ROOT / ".github" / "workflows" / "test.yml"
CASES = 40


def run_part(folder, part, *options):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", *options, "test_x.py"],
        cwd=folder,
        env={**os.environ, "TEST_SHARD": part},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=120,
    )


@pytest.fixture
def suite(tmp_path):
    """A small suite with the real conftest.py."""
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    (tmp_path / "conftest.py").write_text(conftest, encoding="utf-8")
    (tmp_path / "test_x.py").write_text(
        "import pytest\n\n\n"
        f"@pytest.mark.parametrize('n', range({CASES}))\n"
        "def test_x(n):\n    pass\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("options", [(), ("-n", "2")], ids=["one-process", "xdist"])
def test_the_parts_hold_each_test_once(suite, options):
    ran = []
    for part in ("1/2", "2/2"):
        p = run_part(suite, part, *options)
        assert p.returncode == 0, p.stdout + p.stderr
        mine = re.findall(r"^PASSED (\S+)", p.stdout, re.MULTILINE)
        assert f"shard {part}: {len(mine)} of {CASES} tests" in p.stdout
        assert 0 < len(mine) < CASES
        ran += mine
    assert len(ran) == len(set(ran)) == CASES


@pytest.mark.parametrize("part", ["", "1/1"])
def test_no_split_runs_every_test(suite, part):
    p = run_part(suite, part)
    assert f"{CASES} passed" in p.stdout, p.stdout + p.stderr


@pytest.mark.parametrize("part", ["0/3", "4/3", "1", "x", "1/3 "])
def test_a_bad_part_stops_the_run(suite, part):
    p = run_part(suite, part, "-n", "2")
    assert p.returncode not in (0, 5), p.stdout  # 5: no test ran
    assert "TEST_SHARD" in p.stderr and "Traceback" not in p.stderr


def jobs(text):
    """The matrix rows of test.yml: one `- {key: value, ...}` in a line."""
    rows = re.findall(r"^\s+- \{(os: .+)\}$", text, re.MULTILINE)
    return [dict(re.findall(r"(\w+): \"?([^\",]+)\"?", row)) for row in rows]


def test_the_workflow_starts_every_part():
    """Two rows that GitHub merges, or a missing one, would leave tests out of a green run."""
    text = TEST_YML.read_text(encoding="utf-8")
    rows = jobs(text)
    systems = {}
    for row in rows:
        key = (row["os"], row["python"])
        systems.setdefault(key, []).append(row.get("shard", "1/1"))
    assert {os_ for os_, _ in systems} == {
        "windows-latest",
        "ubuntu-latest",
        "macos-latest",
    }
    for key, parts in systems.items():
        n = len(parts)
        assert sorted(parts) == [f"{i}/{n}" for i in range(1, n + 1)], key
    # A matrix with other keys would make GitHub merge the rows
    matrix = re.search(r"^( +)matrix:\n(.*?)^\1\S|\Z", text, re.MULTILINE | re.DOTALL)
    keys = re.findall(rf"^{matrix[1]}  (\w+):", matrix[2], re.MULTILINE)
    assert keys == ["include"]
    assert "TEST_SHARD: ${{ matrix.shard }}" in text
