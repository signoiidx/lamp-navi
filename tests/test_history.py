import unittest
from datetime import datetime

from lamp_navi.history import LampHistory, day_start

from .helpers import chart


def ts(*args):
    return datetime(*args).timestamp()


def log(sha, clear, oldclear, date):
    return {"sha256": sha, "clear": clear, "oldclear": oldclear, "date": date}


class DayStartTest(unittest.TestCase):
    def test_late_night_belongs_to_previous_day(self):
        self.assertEqual(day_start(ts(2026, 12, 20, 3, 0)), datetime(2026, 12, 19, 5))
        self.assertEqual(day_start(ts(2026, 12, 20, 5, 0)), datetime(2026, 12, 20, 5))
        self.assertEqual(day_start(ts(2026, 12, 20, 23, 0)), datetime(2026, 12, 20, 5))


class LampHistoryTest(unittest.TestCase):
    def test_counts_only_improvements_over_best(self):
        h = LampHistory()
        h.add([
            log("a", 1, 0, 100),   # 初プレーで FAILED
            log("a", 4, 1, 200),   # EASY
            log("a", 3, 0, 300),   # 別 mode の初プレー（LA）：自己ベストより下なので数えない
            log("a", 5, 4, 400),   # NORMAL
        ])
        self.assertEqual([(u["old"], u["new"]) for u in h.updates], [(0, 1), (1, 4), (4, 5)])
        self.assertEqual(h.last_date, 400)

    def test_incremental_add(self):
        h = LampHistory()
        h.add([log("a", 4, 1, 100)])
        h.add([log("a", 4, 3, 200)])  # 別 mode の EASY：もう持っているので数えない
        self.assertEqual(len(h.updates), 1)

    def test_summary(self):
        c = chart(level=5)
        other_table = chart(table="satellite", level=1)
        other_table.sha256 = c.sha256  # 同じ譜面が 2 つの表にある
        by_sha = {c.sha256: [c, other_table]}
        now = ts(2026, 12, 20, 22, 0)
        h = LampHistory()
        h.add([
            log(c.sha256, 1, 0, ts(2026, 11, 1, 20, 0)),    # 30 日より前
            log(c.sha256, 3, 1, ts(2026, 12, 15, 20, 0)),   # 7 日以内
            log(c.sha256, 4, 3, ts(2026, 12, 20, 21, 0)),   # 今日
            log("not_in_table", 4, 0, ts(2026, 12, 20, 21, 30)),
        ])
        s = h.summary(by_sha, active=["official"], now=now)
        self.assertEqual(s["counts"]["today"], {"n": 1, "easy": 1})
        self.assertEqual(s["counts"]["week"], {"n": 2, "easy": 1})
        self.assertEqual(s["counts"]["month"], {"n": 2, "easy": 1})
        self.assertEqual(len(s["today"]), 1)
        self.assertEqual(s["today"][0]["label"], c.label)  # 提案に使っている表の譜面の名前を出す
        self.assertEqual((s["today"][0]["old"], s["today"][0]["new"]), ("LA", "EASY"))
        self.assertEqual(s["weeks"][0]["label"], "12/14〜12/20")
        self.assertEqual(s["weeks"][0]["n"], 2)
        self.assertEqual(s["last"], "2026/12/20")

    def test_summary_empty(self):
        s = LampHistory().summary({}, now=ts(2026, 12, 20, 12))
        self.assertEqual(s["today"], [])
        self.assertIsNone(s["last"])
        self.assertEqual(len(s["weeks"]), 8)


if __name__ == "__main__":
    unittest.main()
