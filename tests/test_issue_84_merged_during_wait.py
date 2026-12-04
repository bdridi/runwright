"""Reproduction de #84 : une PR mergée sur GitHub pendant `wait_ci` fait escalader `unknown_mergeable`.

GitHub ne calcule plus de mergeabilité pour une PR mergée (`mergeable` = UNKNOWN). `wait_ci` lit la CI et la
mergeabilité sans regarder l'état de la PR : il attend le délai de grâce, puis rend `unknown_mergeable`, que le
workflow escalade, alors que le nœud `merge` saurait conclure `already_merged`.
"""

import unittest
from unittest import mock

from runwright import actions
from tests.test_actions import _ctx


def _pr_mergee_sur_github(ci):
    """Une PR #7 que le director a mergée à la main : GitHub la dit mergée, sa mergeabilité inconnue."""
    ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
    host = ctx.ports.code_host
    host.merged.append(7)
    host.ci, host.merge_state = ci, "unknown"
    return ctx


class TestWaitCiSurUnePrDejaMergee(unittest.TestCase):

    def test_wait_ci_rend_ok_pour_une_pr_mergee_pendant_l_attente(self):
        for ci in ("green", "none"):
            with self.subTest(ci=ci), mock.patch("time.sleep"):
                resultat = actions.wait_ci(_pr_mergee_sur_github(ci))
                self.assertEqual("ok", resultat.result,
                                 f"a pull request already merged on GitHub (ci {ci}) escalates {resultat.result}")

    def test_wait_ci_n_attend_pas_le_delai_de_grace_pour_une_pr_deja_mergee(self):
        with mock.patch("time.sleep") as pause:
            actions.wait_ci(_pr_mergee_sur_github("green"))
        pause.assert_not_called()


if __name__ == "__main__":
    unittest.main()
