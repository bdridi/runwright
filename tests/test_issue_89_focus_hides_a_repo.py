"""Reproduction of #89: the focus set by a red `wait_ci` hides from `publish` a repo that moved forward.

In build-58-8056, a red `wait_ci` on `api` sets the focus `[api]` (faulty node `wait_ci`, which never passes again
with success). The architect, consulted during `code`, commits on the run branch of `specs`; `publish`, restricted to
the focus, only pushes `api`. Then `send_back --repo specs` changes nothing: `scope.focus_on` keeps the focus already
set, and `publish` replays `api` alone again.
"""

import unittest

from runwright.engine import ActionResult
from tests.test_engine import EngineCase, node, workflow


class TestFocusOfWaitCiAndPublish(EngineCase):

    def setUp(self):
        super().setUp()
        self.two_repos()
        self.actions["ci"] = self._ci()

    def _ci(self):
        """A test `wait_ci`: plays every repo in play, like the real one (`plays_all_in_play`)."""
        def ci(ctx):
            self.calls.append(("ci", ctx.repo["name"]))
            return ActionResult(self.outcomes["ci"].pop(0), {})
        ci.plays_all_in_play = True
        return ci

    def _push(self):
        """A test `push`: plays every repo in play, like the real one."""
        def push(ctx):
            self.calls.append(("push", ctx.repo["name"]))
            return ActionResult("ok", {})
        push.plays_all_in_play = True
        return push

    def _build(self):
        return workflow(
            "publish",
            node("publish", "action", "push", {"ok": "wait_ci"}, for_each="repos"),
            node("wait_ci", "action", "ci", {"ok": "done", "red": ("publish", 1)},
                 for_each="repos"),
        )

    def _pushed(self):
        return [repo for name, repo in self.calls if name == "push"]

    def test_publish_also_pushes_a_repo_outside_the_focus(self):
        """Documents the rule with a `push` marked like the real one; the mark is carried by `test_actions.py`."""
        self.actions["push"] = self._push()
        # api red then green; web, outside the focus, received in the meantime the commit of a consulted role
        self.outcomes["ci"] = ["red", "ok", "ok"]  # wait_ci stops at the first red repo
        self.assertEqual(self.run_of(self._build()).play(wait=False), "done")
        self.assertEqual(["api", "web", "api", "web"], self._pushed(),
                         "after wait_ci went red on api, publish pushed only the focused repo: "
                         "a commit on web's run branch stays unpushed")

    def test_send_back_repo_replays_this_repo_even_if_a_focus_is_set(self):
        self.outcomes["ci"] = ["red", "red", "ok", "ok"]  # api red twice: `wait_ci.loop` escalates
        run = self.run_of(self._build())
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.state_.context["focus"], ["api"])
        del self.calls[:]
        self.say("remedy", {"remedy": "send_back", "node": "publish", "repo": "web"})
        run.play(wait=False)
        self.assertIn("web", self._pushed(),
                      f"send_back --repo web replayed publish for {self._pushed()} only")


if __name__ == "__main__":
    unittest.main()
