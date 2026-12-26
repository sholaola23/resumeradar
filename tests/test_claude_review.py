"""The PR review script retries once when a tool call fails its strict schema."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "claude_review.py"
VERDICT = "CLAUDE-QA: PASS @ abc"


def reply(stop_reason, *content):
    usage = types.SimpleNamespace(
        input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )
    return types.SimpleNamespace(stop_reason=stop_reason, content=list(content), usage=usage, model="fake")


def text(value):
    return types.SimpleNamespace(type="text", text=value)


def tool_call(call_id):
    return types.SimpleNamespace(type="tool_use", id=call_id, name="list_files", input={"path": "pr-head"})


class FakeClient:
    """Stands in for the SDK client, so no request leaves the machine."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.beta = types.SimpleNamespace(messages=self)

    def stream(self, **kwargs):
        self.requests.append(list(kwargs["messages"]))
        stream = mock.MagicMock()
        stream.__enter__.return_value.get_final_message.return_value = self.replies.pop(0)
        return stream


class SchemaFailureTests(unittest.TestCase):
    def review(self, *replies):
        client = FakeClient(replies)
        # The app pins an older SDK than the review workflow, so fake the module.
        sdk = types.SimpleNamespace(
            Anthropic=lambda **_: client, WorkloadIdentityCredentials=lambda **_: None
        )
        with tempfile.TemporaryDirectory() as tmp:
            out, skill = Path(tmp, "review.md"), Path(tmp, "SKILL.md")
            skill.write_text("checklist", encoding="utf-8")
            env = dict.fromkeys(
                ("PR", "BASE", "HEAD", "ANTHROPIC_FEDERATION_RULE_ID", "ANTHROPIC_ORGANIZATION_ID",
                 "ANTHROPIC_SERVICE_ACCOUNT_ID", "ANTHROPIC_WORKSPACE_ID"), "x")
            # PR 105 renames SKILL to CHECKLIST, so set both.
            env.update(SKILL=str(skill), CHECKLIST=str(skill), REVIEW_OUT=str(out))
            with mock.patch.dict(sys.modules, anthropic=sdk), mock.patch.dict(os.environ, env):
                spec = importlib.util.spec_from_file_location("claude_review", SCRIPT)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.run_tool = mock.Mock(return_value=("ok", False))
                self.assertEqual(module.main(), 0)
            return client, module.run_tool, out.read_text(encoding="utf-8")

    def test_failed_reply_is_dropped_and_the_same_request_sent_again(self):
        client, run_tool, review = self.review(
            reply("tool_use", tool_call("good")),
            reply("schema_enforcement_failed", text("half a review"), tool_call("bad")),
            reply("end_turn", text(VERDICT)),
        )
        self.assertEqual(client.requests[1], client.requests[2])
        run_tool.assert_called_once()
        self.assertEqual(review, VERDICT + "\n")

    def test_second_failure_stops_with_no_review(self):
        client, run_tool, review = self.review(
            reply("schema_enforcement_failed", text(VERDICT)),
            reply("schema_enforcement_failed", text(VERDICT)),
        )
        self.assertEqual(len(client.requests), 2)
        run_tool.assert_not_called()
        self.assertEqual(review, "")

    def test_retry_is_once_per_review_not_once_per_turn(self):
        client, _, review = self.review(
            reply("schema_enforcement_failed", tool_call("bad")),
            reply("tool_use", tool_call("good")),
            reply("schema_enforcement_failed", text(VERDICT)),
        )
        self.assertEqual(len(client.requests), 3)
        self.assertEqual(review, "")


if __name__ == "__main__":
    unittest.main()
