import json
from statistics import fmean
import unittest
from benchmarks.human import assess
from benchmarks.human_report import RUN


class PublicStudy(unittest.TestCase):
    def test_rank_order(self):
        order = [2,5,3,1,4]
        self.assertEqual(assess(order,order)["ndcg5"],1)
        self.assertEqual(assess(order,order[::-1])["pairwise"],0)
        with self.assertRaises(ValueError):
            assess(order,[2,5,3,2,4])

    def test_valid_only(self):
        data = json.loads((RUN/"summary.json").read_bytes())
        records = [json.loads(line) for line in (RUN/"predictions.ndjson").read_bytes().splitlines()]
        self.assertEqual(len(records),30)
        for model in data["models"]:
            values=[r["results"][model["key"]]["reviewers"] for r in records]
            self.assertEqual(sum(i is not None for pair in values for i in pair),58)
            for metric in ("pairwise","ndcg5","top1"):
                means=[fmean(j[metric] for j in pair if j) for pair in values]
                self.assertAlmostEqual(fmean(means),model[metric])
