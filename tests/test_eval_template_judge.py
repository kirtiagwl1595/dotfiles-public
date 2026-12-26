"""The LLM judge in the project template: a reply with no verdict is a judge error, never a crash or a FAIL."""

import importlib.util
import sys
from types import SimpleNamespace

import pytest
from hookrun import ROOT

# The `eval` mark is registered in a new project, not here
pytestmark = pytest.mark.filterwarnings("ignore::pytest.PytestUnknownMarkWarning")
TEMPLATE = ROOT / "claude/templates/project/evals/test_evals.py"


@pytest.fixture
def judge(monkeypatch):
    """Call llm_judge with a fake SDK that returns this stop reason and text; returns (verdict, request)."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)  # no cache in the template
    spec = importlib.util.spec_from_file_location("template_evals", TEMPLATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("EVAL_JUDGE_MODEL", "judge-under-test")

    def call(stop_reason, text):
        request = {}

        def create(**kwargs):
            request.update(kwargs)
            blocks = [SimpleNamespace(type="thinking", thinking="")]
            if text is not None:
                blocks.append(SimpleNamespace(type="text", text=text))
            return SimpleNamespace(stop_reason=stop_reason, content=blocks)

        messages = SimpleNamespace(create=create)
        client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
        fake = SimpleNamespace(Anthropic=lambda: client)
        monkeypatch.setitem(sys.modules, "anthropic", fake)
        return module.llm_judge("output", "criteria"), request

    return call


@pytest.mark.parametrize(
    ("stop_reason", "text", "verdict"),
    [
        ("end_turn", "Good.\nPASS", True),
        ("end_turn", "Bad.\nFAIL", False),
        ("refusal", None, False),
    ],
)
def test_a_full_reply_gives_the_verdict(judge, stop_reason, text, verdict):
    assert judge(stop_reason, text)[0] is verdict


@pytest.mark.parametrize(
    ("stop_reason", "text"),
    [
        ("max_tokens", None),
        ("max_tokens", "The output says PASS"),
        ("end_turn", None),
        ("end_turn", " \n"),
    ],
)
def test_a_cut_off_or_empty_reply_is_a_judge_error(judge, stop_reason, text):
    with pytest.raises(RuntimeError, match=f"no verdict.*{stop_reason}"):
        judge(stop_reason, text)


def test_the_limit_leaves_room_for_thinking(judge):
    # Thinking counts toward max_tokens, also when the reply does not show it
    assert judge("end_turn", "PASS")[1]["max_tokens"] >= 16000
