"""Pin the complete authored study, including candidate order and labels."""
from collections import Counter
from hashlib import sha256
import json
import unittest

from benchmarks.corpus import SPLIT_SIZES, VERSION, iter_groups


class CorpusTest(unittest.TestCase):
    def test_corpus_contract(self):
        digests = {
            "train": "23e8b9f0bf0f17f9e6b2687cd378193537f0e475738e3b00e9099c236ffa3318",
            "dev": "beb7793ec465840eb8ec7b71d3d1981dfef998fc1c8ef392da4f65cf3571adf4",
            "test": "e6b94924143c24556f7a25ece6f28bf4da0626db3750045d19c4930a98b7051f",
        }
        self.assertEqual(VERSION, "evidence-1")
        self.assertEqual(SPLIT_SIZES, {"train": 2400, "dev": 360, "test": 900})
        identifiers, briefs, passages = set(), set(), set()
        for split, size in SPLIT_SIZES.items():
            digest = sha256()
            families = Counter()
            for group in iter_groups(split):
                digest.update((json.dumps(group, sort_keys=True, separators=(",", ":"),
                                          ensure_ascii=False) + "\n").encode())
                self.assertNotIn(group["id"], identifiers)
                identifiers.add(group["id"])
                self.assertNotIn(group["brief"], briefs)
                briefs.add(group["brief"])
                families[group["family"]] += 1
                self.assertEqual(len(group["rows"]), 30)
                self.assertEqual({r["grade"] for r in group["rows"]}, {0, 1, 2, 3})
                for row in group["rows"]:
                    self.assertNotIn(row["id"], identifiers)
                    identifiers.add(row["id"])
                    self.assertTrue(row["text"].strip())
                    self.assertNotIn(row["text"], passages)
                    passages.add(row["text"])
                    if split != "test":
                        self.assertNotIn("consumer goods manufacturer", row["text"])
            self.assertEqual(len(families), 20)
            self.assertEqual(set(families.values()), {size // 20})
            self.assertEqual(digest.hexdigest(), digests[split])

    def test_invalid_split(self):
        with self.assertRaises(ValueError):
            list(iter_groups("unknown"))
