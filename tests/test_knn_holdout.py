import unittest

from scripts.simulation.knn_holdout import select_weight


class SelectionTests(unittest.TestCase):
    def test_selection_uses_total_error_and_excludes_holdout(self):
        protocol = dict(validation_games=["v"],test_game={"game_id":"t"},weights=[1.,1.5,2.])
        def report(loss):
            return dict(games=["v"], predictions=[
                dict(game_id="v",repeat=i,side=side,total_absolute_error=loss,
                     margin_absolute_error=10-loss,brier=.2)
                for side in ("baseline","scenario") for i in range(20)])
        reports = {1.:report(3),1.5:report(2),2.:report(2)}
        self.assertEqual(select_weight(protocol,reports)[0],1.5)
        reports[1.]["games"] = ["t"]
        with self.assertRaises(ValueError):
            select_weight(protocol,reports)
