import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import labeler  # noqa: E402
from labeler import RETRY, LabelError, Labeler, clean, first_request  # noqa: E402

SESSION = {"agent": "claude", "kind": "id", "value": "938055a8-c71f-4e89-b618-9afae7985c08"}


class CleanTest(unittest.TestCase):
    def test_table(self):
        cases = [
            ("firebase-exit\n", "firebase-exit"),
            ("  `Daxus UI review`  ", "daxus-ui-review"),
            ('"keybind_swap"', "keybind-swap"),
            ("ci/cd setup", "ci-cd-setup"),
            ("\n\nnode.js upgrade", "node.js-upgrade"),
            ("backend-migration-brainstorm", "backend"),  # two words would be 17
            ("auth-token-refresh-flow", "auth-token"),
            ("one two three four", "one-two-three"),
            ("internationalization-work", "internationalization"[:16]),
            ("", ""),
            ("…", ""),
            ("I cannot name this session because the title is empty.", ""),
        ]
        for reply, expected in cases:
            with self.subTest(reply=reply):
                self.assertEqual(clean(reply), expected)


class FirstRequestTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.dir.name})
        patch.start()
        self.addCleanup(patch.stop)

    def transcript(self, *entries):
        project = os.path.join(self.dir.name, "projects", "-src-api")
        os.makedirs(project, exist_ok=True)
        with open(os.path.join(project, SESSION["value"] + ".jsonl"), "w") as f:
            f.write("not json\n")
            for entry in entries:
                f.write(json.dumps(entry) + "\n")

    def user(self, content, **extra):
        return dict({"type": "user", "message": {"role": "user", "content": content}}, **extra)

    def test_first_typed_prompt(self):
        self.transcript(
            {"type": "mode", "mode": "normal"},
            self.user("<command-name>/clear</command-name>"),
            self.user("hidden", isMeta=True),
            self.user("[Request interrupted by user for tool use]"),
            self.user([{"type": "tool_result", "content": "x"}]),
            self.user([{"type": "text", "text": "move the  backend\noff firebase"}]),
            self.user("later prompt"),
        )
        self.assertEqual(first_request(SESSION), "move the backend off firebase")

    def test_long_prompt_is_shortened(self):
        self.transcript(self.user("x" * 5000))
        self.assertEqual(len(first_request(SESSION)), labeler.REQUEST_CHARS)

    def test_no_transcript_or_other_agent(self):
        self.assertEqual(first_request(SESSION), "")
        self.transcript(self.user("hello"))
        self.assertEqual(first_request(None), "")
        self.assertEqual(first_request(dict(SESSION, agent="pi")), "")
        self.assertEqual(first_request(dict(SESSION, value="../*")), "")


class LabelerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "names.json")
        self.calls = []
        self.reply = "queue-fix"
        self.logged = []
        self.labeler = self.make()

    def make(self):
        return Labeler(self.path, write=self.write, log=self.logged.append, threaded=False)

    def write(self, project, title, session):
        self.calls.append((project, title, session))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def test_answer_is_collected_and_saved(self):
        self.labeler.ask("p1", "Fix the queue", "api", SESSION, 100.0)
        self.assertTrue(self.labeler.waiting("p1", "Fix the queue"))
        self.assertIsNone(self.labeler.label("p1", "Fix the queue"))
        self.labeler.drain()
        self.assertEqual(self.labeler.collect(101.0), ["p1"])
        self.assertEqual(self.calls, [("api", "Fix the queue", SESSION)])
        self.assertEqual(self.labeler.label("p1", "Fix the queue"), "queue-fix")
        self.assertIsNone(self.labeler.label("p1", "Another title"))
        self.labeler.save()
        self.assertEqual(self.make().label("p1", "Fix the queue"), "queue-fix")

    def test_asked_once_per_title(self):
        for _ in range(3):
            self.labeler.ask("p1", "Fix the queue", "api", None, 100.0)
        self.labeler.drain()
        self.assertEqual(len(self.calls), 1)

    def test_title_changed_while_queued_drops_the_old_call(self):
        self.labeler.ask("p1", "Old", "api", None, 100.0)
        self.labeler.ask("p1", "New", "api", None, 100.0)
        self.labeler.drain()
        self.assertEqual([c[1] for c in self.calls], ["New"])
        self.assertEqual(self.labeler.collect(101.0), ["p1"])
        self.assertEqual(self.labeler.label("p1", "New"), "queue-fix")

    def test_failure_is_logged_and_retried_only_after_a_while(self):
        self.reply = LabelError("claude is not on PATH")
        self.labeler.ask("p1", "Fix the queue", "api", None, 100.0)
        self.labeler.drain()
        self.assertEqual(self.labeler.collect(101.0), ["p1"])
        self.assertEqual(self.logged, ["label p1: claude is not on PATH"])
        self.assertFalse(self.labeler.waiting("p1", "Fix the queue"))
        self.labeler.ask("p1", "Fix the queue", "api", None, 102.0)
        self.labeler.drain()
        self.assertEqual(len(self.calls), 1)
        self.labeler.ask("p1", "Fix the queue", "api", None, 101.0 + RETRY)
        self.labeler.drain()
        self.assertEqual(len(self.calls), 2)

    def test_forget_move_and_keep(self):
        for pane_id in ("p1", "p2"):
            self.labeler.ask(pane_id, "Fix the queue", "api", None, 100.0)
        self.labeler.drain()
        self.labeler.collect(101.0)
        self.labeler.move("p1", "p9")
        self.labeler.forget("p1")
        self.assertEqual(self.labeler.label("p9", "Fix the queue"), "queue-fix")
        self.assertIsNone(self.labeler.label("p1", "Fix the queue"))
        self.labeler.keep({"p9"})
        self.assertIsNone(self.labeler.label("p2", "Fix the queue"))

    def test_corrupt_file_starts_empty(self):
        with open(self.path, "w") as f:
            f.write("{nope")
        self.assertEqual(self.make().entries, {})


class WriteLabelTest(unittest.TestCase):
    def test_no_claude(self):
        with mock.patch.object(labeler.shutil, "which", return_value=None):
            with self.assertRaisesRegex(LabelError, "not on PATH"):
                labeler.write_label("api", "Fix the queue", None)

    def run_claude(self, **result):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        done.configure_mock(**result)
        with mock.patch.object(labeler.shutil, "which", return_value="/bin/claude"), \
                mock.patch.dict(os.environ, {"HERDR_PANE_ID": "w1:p1"}), \
                mock.patch.object(labeler.subprocess, "run", return_value=done) as run:
            try:
                return labeler.write_label("api", "Fix the queue", None), run
            except LabelError as exc:
                return exc, run

    def test_reply_becomes_the_label(self):
        label, run = self.run_claude(stdout="Queue Fix\n")
        self.assertEqual(label, "queue-fix")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["/bin/claude", "-p", "--model", labeler.MODEL])
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn("Session title: Fix the queue", run.call_args.kwargs["input"])
        self.assertNotIn("HERDR_PANE_ID", run.call_args.kwargs["env"])

    def test_failed_or_unusable_reply_raises(self):
        error, _ = self.run_claude(returncode=1, stderr="warming up\nnot logged in\n")
        self.assertIn("not logged in", str(error))
        error, _ = self.run_claude(stdout="\n")
        self.assertIn("unusable reply", str(error))


if __name__ == "__main__":
    unittest.main()
