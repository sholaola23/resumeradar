"""The PR review script: one retry after a schema failure, and the cost limit."""
import copy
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


def reply(stop_reason, *content, output=1, cache_read=0, cache_write=0):
    usage = types.SimpleNamespace(
        input_tokens=1, output_tokens=output, cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write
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
        self.max_tokens = []
        self.spent = 0.0
        self.beta = types.SimpleNamespace(messages=self)

    def stream(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs["messages"]))
        self.max_tokens.append(kwargs["max_tokens"])
        message = self.replies.pop(0)
        if callable(message):  # a reply that depends on the room it was given
            message = message(kwargs["max_tokens"])
        u = message.usage
        self.spent += (  # Opus 5.6 list prices, kept apart from the script's own table
            u.input_tokens * 4 + u.cache_read_input_tokens * 0.2
            + u.cache_creation_input_tokens * 5 + u.output_tokens * 20
        ) / 1_000_000
        stream = mock.MagicMock()
        stream.__enter__.return_value.get_final_message.return_value = message
        return stream


class ReviewCase(unittest.TestCase):
    def review(self, *replies, tool_output="ok"):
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
                self.module = module
                module.run_tool = mock.Mock(return_value=(tool_output, False))
                self.assertEqual(module.main(), 0)
            return client, module.run_tool, out.read_text(encoding="utf-8")


class SchemaFailureTests(ReviewCase):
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


class CostLimitTests(ReviewCase):
    def test_soft_limit_refuses_tools_and_asks_for_the_review(self):
        # Each tool turn costs $0.25, so the second one crosses the soft limit.
        client, run_tool, review = self.review(
            reply("tool_use", tool_call("a"), output=12_500),
            reply("tool_use", tool_call("b"), output=12_500),
            reply("end_turn", text(VERDICT)),
        )
        run_tool.assert_called_once()
        last = client.requests[2][-1]["content"]
        self.assertTrue(last[0]["is_error"])
        self.assertIn("must be CHANGES NEEDED", last[-1]["text"])
        self.assertTrue(review.startswith("Note: this review stopped reading at its cost limit"))
        self.assertTrue(review.endswith(VERDICT + "\n"))  # the workflow reads the last line

    def test_no_request_is_sent_without_room_for_a_reply(self):
        client, _, review = self.review(reply("tool_use", tool_call("a"), output=31_000), reply("end_turn", text(VERDICT)))
        self.assertEqual(len(client.requests), 1)
        self.assertIn("stopped at its $0.60 cost limit", review)
        self.assertNotIn("CLAUDE-QA", review)

    def test_replies_that_use_all_their_room_stay_under_the_limit(self):
        def greedy(room):
            return reply("tool_use", tool_call("g"), output=room, cache_read=52_000, cache_write=2_000)

        client, _, _ = self.review(reply("tool_use", tool_call("a"), output=12_000, cache_write=40_000), *[greedy] * 10)
        self.assertGreater(len(client.requests), 1)
        self.assertLessEqual(client.spent, 0.60)

    def test_one_turn_runs_eight_calls_and_answers_the_rest(self):
        client, run_tool, _ = self.review(
            reply("tool_use", *[tool_call(str(n)) for n in range(12)]), reply("end_turn", text(VERDICT))
        )
        results = client.requests[1][-1]["content"]
        self.assertEqual(run_tool.call_count, 8)
        self.assertEqual([r["tool_use_id"] for r in results], [str(n) for n in range(12)])
        self.assertTrue(all(r["is_error"] for r in results[8:]))

    def test_one_turn_of_tool_output_is_cut_on_a_whole_line(self):
        client, _, _ = self.review(
            reply("tool_use", *[tool_call(str(n)) for n in range(3)]),
            reply("end_turn", text(VERDICT)),
            tool_output=("y" * 99 + "\n") * 500,  # 50,000 characters a call
        )
        first, second, third = (r["content"] for r in client.requests[1][-1]["content"])
        kept = second.split("\n[output cut")[0]
        self.assertLessEqual(len(first) + len(kept), 80_000)
        self.assertEqual(kept.splitlines()[-1], "y" * 99)
        self.assertTrue(third.startswith("Not run"))

    def test_a_schema_failure_counts_towards_the_limit(self):
        # The thrown-away reply costs $0.40, so the retry gets far less room.
        client, _, review = self.review(
            reply("schema_enforcement_failed", tool_call("bad"), output=20_000), reply("end_turn", text(VERDICT))
        )
        self.assertEqual(client.requests[0], client.requests[1])
        self.assertLessEqual(client.max_tokens[1] * 20 / 1_000_000, 0.60 - client.spent + 0.01)
        self.assertEqual(review, VERDICT + "\n")

    def test_a_schema_failure_near_the_limit_still_gets_a_write_up(self):
        client, _, review = self.review(
            reply("tool_use", tool_call("a"), output=4_000, cache_write=40_000),
            reply("schema_enforcement_failed", tool_call("bad"), output=8_000, cache_read=40_000),
            reply("end_turn", text(VERDICT)),
        )
        self.assertIn("must be CHANGES NEEDED", client.requests[2][-1]["content"][-1]["text"])
        self.assertTrue(review.endswith(VERDICT + "\n"))

    def test_a_reply_cut_off_before_the_limit_still_gets_a_write_up(self):
        client, _, review = self.review(
            reply("tool_use", tool_call("a"), output=6_000, cache_write=40_000),
            lambda room: reply("max_tokens", text("half a rev"), output=room, cache_read=46_000),
            reply("end_turn", text(VERDICT)),
        )
        # The cut reply is dropped; only the note is added to what was sent.
        self.assertEqual(len(client.requests[2]), len(client.requests[1]))
        self.assertIn("must be CHANGES NEEDED", client.requests[2][-1]["content"][-1]["text"])
        self.assertGreaterEqual(client.max_tokens[2], 6_000)
        self.assertNotIn("half a rev", review)
        self.assertTrue(review.endswith(VERDICT + "\n"))

    def test_a_first_reply_cut_off_keeps_the_task_and_adds_the_note(self):
        client, _, _ = self.review(
            lambda room: reply("max_tokens", output=room), reply("end_turn", text(VERDICT))
        )
        task, note = client.requests[1][0]["content"]
        self.assertEqual(task["text"], client.requests[0][0]["content"])
        self.assertIn("cost limit", note["text"])

    def test_a_write_up_that_is_cut_off_never_ends_in_a_verdict(self):
        _, _, review = self.review(
            lambda room: reply("max_tokens", output=room), reply("max_tokens", text(VERDICT), output=5_000)
        )
        self.assertTrue(review.strip().splitlines()[-1].startswith("Claude review was cut off"))

    def test_a_long_reply_leaves_room_for_the_write_up(self):
        rooms = []

        def greedy(room):
            rooms.append(room)
            return reply("tool_use", tool_call("b"), output=room, cache_read=60_000)

        def write_up(room):
            # Reads back the long reply and about 500 characters of notes (150
            # tokens at most), then uses all its own room.
            return reply("end_turn", text(VERDICT), output=room, cache_read=60_000, cache_write=rooms[0] + 150)

        client, _, _ = self.review(reply("tool_use", tool_call("a"), cache_write=60_000), greedy, write_up)
        self.assertGreaterEqual(client.max_tokens[2], 6_000)
        self.assertLessEqual(client.spent, 0.60)

    def test_tool_calls_after_the_note_stop_the_review(self):
        client, _, review = self.review(
            *[reply("tool_use", tool_call(str(n)), output=12_500) for n in range(2)],
            *[reply("tool_use", tool_call(str(n))) for n in range(2, 6)],
        )
        self.assertEqual(len(client.requests), 4)
        self.assertIn("stopped at its $0.60 cost limit", review)

    def test_a_turn_of_many_calls_on_a_large_prompt_still_gets_a_review(self):
        # A run of parallel calls is one cache position, so the 60,000-token
        # prompt is still read from the cache and the review has room.
        client, run_tool, review = self.review(
            reply("tool_use", tool_call("a"), cache_write=60_000),
            reply("tool_use", text("why"), text("plan"), *[tool_call(str(n)) for n in range(8)],
                  output=2_000, cache_read=60_000, cache_write=2_000),
            reply("end_turn", text(VERDICT), output=3_000, cache_read=62_000, cache_write=2_000),
        )
        self.assertEqual(run_tool.call_count, 9)
        self.assertEqual(review, VERDICT + "\n")

    def test_reading_back_a_large_prompt_counts_towards_the_limit(self):
        # 500,000 cached tokens cost $0.10 to read on each later request.
        client, _, _ = self.review(
            reply("tool_use", tool_call("a"), cache_read=500_000), reply("end_turn", text(VERDICT))
        )
        self.assertLess(client.max_tokens[1], 8_000)

    def test_no_request_is_sent_for_a_uselessly_short_reply(self):
        # $0.57 spent leaves room for under 1,500 tokens.
        client, _, review = self.review(
            reply("schema_enforcement_failed", tool_call("bad"), output=28_500), reply("end_turn", text(VERDICT))
        )
        self.assertEqual(len(client.requests), 1)
        self.assertIn("stopped at its $0.60 cost limit", review)

    def test_a_cut_file_read_says_which_line_comes_next(self):
        self.review(reply("end_turn", text(VERDICT)))
        out = self.module.cut_turn_output("7\tone\n8\ttwo\n9\tthree", 14, "read_file")
        self.assertTrue(out.startswith("7\tone\n8\ttwo\n[output cut"))
        self.assertIn("offset=9]", out)

    def test_a_schema_failure_at_the_limit_is_not_retried(self):
        client, _, review = self.review(
            reply("schema_enforcement_failed", tool_call("bad"), output=30_000), reply("end_turn", text(VERDICT))
        )
        self.assertEqual(len(client.requests), 1)
        self.assertIn("stopped at its $0.60 cost limit", review)


if __name__ == "__main__":
    unittest.main()
