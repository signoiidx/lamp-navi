import unittest

from lamp_navi.analysis import (BP_BONUS, NO_BP, STUCK_FAILS, STUCK_PENALTY, Profile, _adjust, build_menu,
                                candidates, type_label)

from .helpers import chart, ladder


class ChartTest(unittest.TestCase):
    def test_lamp_is_max_of_ir_and_local(self):
        c = chart(lamp=0, ir=4, local=1)
        self.assertEqual(c.lamp, 4)

    def test_fails(self):
        self.assertEqual(chart(playcount=12, clearcount=3).fails, 9)
        self.assertEqual(chart().fails, 0)

    def test_bp_rate(self):
        self.assertAlmostEqual(chart(notes=2000, minbp=100).bp_rate, 0.05)
        self.assertIsNone(chart(minbp=NO_BP).bp_rate)
        self.assertIsNone(chart(minbp=None).bp_rate)
        self.assertIsNone(chart(notes=0, minbp=10).bp_rate)

    def test_type_label(self):
        self.assertEqual(type_label("2500〜"), "ノーツ2500以上")
        self.assertEqual(type_label("SCRATCH高"), "皿が多い")
        self.assertEqual(type_label("unknown"), "unknown")


class FrontierTest(unittest.TestCase):
    def test_frontier_per_gauge(self):
        p = Profile("official", ladder())
        self.assertEqual(p.frontier[4], 5)  # ★5 で EASY 以上が 3 割
        self.assertEqual(p.frontier[5], 5)  # ★5 の NORMAL は 0 割
        self.assertEqual(p.frontier[6], 1)  # HARD は 1 つもない

    def test_frontier_needs_enough_plays(self):
        cs = [chart(level=1, lamp=4) for _ in range(4)]  # 5 譜面に届かない
        self.assertIsNone(Profile("official", cs).frontier[4])

    def test_all_cleared_frontier_is_one_above(self):
        cs = [chart(level=lv, lamp=4) for lv in (1, 2) for _ in range(5)]
        self.assertEqual(Profile("official", cs).frontier[4], 3)


class TypesTest(unittest.TestCase):
    def test_weak_note_bin(self):
        cs = ladder()
        # 境目付近（★3〜★6）にノーツ2500以上の未クリア譜面を足す
        cs += [chart(level=lv, lamp=1, notes=2600) for lv in (3, 4) for _ in range(4)]
        p = Profile("official", cs)
        self.assertIn("2500〜", p.weak)
        heavy = next(c for c in cs if c.notes == 2600)
        self.assertTrue(p.is_weak(heavy))


class BpRankTest(unittest.TestCase):
    def make(self):
        cs = ladder()
        group = [chart(level=3, lamp=4, notes=2000, minbp=bp) for bp in (40, 80, 120, 160)]
        return Profile("official", cs + group), group

    def test_rank_within_level_and_lamp(self):
        p, group = self.make()
        self.assertEqual([p.bp_pct(c) for c in group], [0.0, 1 / 3, 2 / 3, 1.0])

    def test_rank_ignored_after_lamp_changes(self):
        p, group = self.make()
        group[0].local_lamp = 5  # セッション中にランプが上がった
        self.assertIsNone(p.bp_pct(group[0]))

    def test_small_group_not_ranked(self):
        cs = ladder() + [chart(level=3, lamp=4, minbp=bp) for bp in (40, 80, 120)]
        p = Profile("official", cs)
        self.assertTrue(all(p.bp_pct(c) is None for c in cs))

    def test_ir_only_lamp_not_ranked(self):
        # ランプが IR（他の機種）のもので、score.db の BP と合わない譜面は比べない
        cs = ladder() + [chart(level=3, lamp=4, minbp=bp) for bp in (40, 80, 120)]
        cs.append(chart(level=3, ir=4, local=1, minbp=10))
        p = Profile("official", cs)
        self.assertTrue(all(p.bp_pct(c) is None for c in cs))


class AdjustTest(unittest.TestCase):
    def test_stuck_penalty(self):
        p = Profile("official", ladder())
        c = chart(level=4, lamp=1, playcount=STUCK_FAILS, clearcount=0)
        adj, why = _adjust(p, c)
        self.assertEqual(adj, -STUCK_PENALTY)
        self.assertIn(f"{STUCK_FAILS} 回クリアならず", why)

    def test_not_stuck_below_threshold_or_cleared(self):
        p = Profile("official", ladder())
        self.assertEqual(_adjust(p, chart(level=4, lamp=1, playcount=STUCK_FAILS - 1, clearcount=0))[0], 0)
        self.assertEqual(_adjust(p, chart(level=4, lamp=4, playcount=30, clearcount=1))[0], 0)

    def test_bp_bonus(self):
        cs = ladder()
        group = [chart(level=3, lamp=4, minbp=bp) for bp in (40, 80, 120, 160)]
        p = Profile("official", cs + group)
        best, worst = _adjust(p, group[0]), _adjust(p, group[-1])
        self.assertEqual(best[0], BP_BONUS)
        self.assertIn("惜しい: BP 40", best[1])
        self.assertEqual(worst[0], -BP_BONUS)
        self.assertEqual(worst[1], "")


class CandidatesTest(unittest.TestCase):
    def test_stuck_chart_ranks_after_fresh_one(self):
        cs = ladder()
        stuck = chart(level=4, lamp=1, notes=2000, playcount=20, clearcount=0)
        fresh = chart(level=4, lamp=1, notes=2000, playcount=2, clearcount=0)
        p = Profile("official", cs + [stuck, fresh])
        score = {x[0].md5: x[3] for x in candidates(p)}
        self.assertLess(score[stuck.md5], score[fresh.md5])

    def test_categories(self):
        cs = ladder()
        easy_lv4 = chart(level=4, lamp=4)  # NORMAL の境目以下で EASY 止まり → ゲージ上げ
        failed_lv3 = chart(level=3, lamp=1)  # EASY の境目の 2 つ下で未クリア → 地力
        noplay = chart(level=5, lamp=0)
        not_owned = chart(level=3, lamp=1, owned=False)
        p = Profile("official", cs + [easy_lv4, failed_lv3, noplay, not_owned])
        cats = {}
        for x in candidates(p):
            cats.setdefault(x[0].md5, set()).add(x[2])
        self.assertEqual(cats[easy_lv4.md5], {"ゲージ上げ"})
        self.assertEqual(cats[failed_lv3.md5], {"地力"})
        self.assertIn("初見", cats[noplay.md5])
        self.assertNotIn(not_owned.md5, cats)


class BuildMenuTest(unittest.TestCase):
    def test_size_unique_and_exclude(self):
        cs = ladder() + [chart(level=lv, lamp=0) for lv in (4, 5, 6) for _ in range(3)]
        p = Profile("official", cs)
        menu = build_menu([p], size=6, noplay_slots=2)
        self.assertEqual(len(menu), 8)
        md5s = [m["md5"] for m in menu]
        self.assertEqual(len(md5s), len(set(md5s)))
        again = build_menu([p], size=6, noplay_slots=2, exclude={md5s[0]})
        self.assertNotIn(md5s[0], [m["md5"] for m in again])

    def test_avoid_prefers_other_charts(self):
        # 地力の候補が十分にあれば（空いた枠も地力で埋まるので 2 回分以上）、作り直しで地力の枠はすべて別の譜面になる
        cs = ladder() + [chart(level=lv, lamp=1, notes=1500 + i) for lv, n in ((2, 5), (3, 5), (4, 4)) for i in range(n)]
        p = Profile("official", cs)
        jiriki = lambda menu: {m["md5"] for m in menu if m["category"] == "地力"}
        first = build_menu([p], size=8, noplay_slots=0)
        second = build_menu([p], size=8, noplay_slots=0, avoid={m["md5"] for m in first})
        self.assertTrue(jiriki(first))
        self.assertFalse(jiriki(first) & jiriki(second))


if __name__ == "__main__":
    unittest.main()
