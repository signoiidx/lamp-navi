import sqlite3
import tempfile
import unittest
from pathlib import Path

from lamp_navi import localdb

SCORE_COLS = ("sha256", "mode", "clear", "epg", "lpg", "egr", "lgr", "minbp", "playcount", "clearcount", "date")


class LocalDbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_score(self, rows):
        path = self.dir / "score.db"
        con = sqlite3.connect(path)
        con.execute(f"create table score ({', '.join(SCORE_COLS)})")
        con.executemany(f"insert into score values ({', '.join('?' * len(SCORE_COLS))})", rows)
        con.commit()
        con.close()
        return str(path)

    def test_load_scores_merges_modes(self):
        db = self.make_score([
            ("a", 0, 4, 100, 100, 50, 50, 30, 10, 2, 1000),
            ("a", 1, 1, 10, 10, 5, 5, 300, 5, 0, 2000),
            ("b", 0, 1, 1, 1, 1, 1, 500, 3, 0, 500),
        ])
        s = localdb.load_scores(db)
        self.assertEqual(s["a"]["clear"], 4)
        self.assertEqual(s["a"]["ex"], 500)
        self.assertEqual(s["a"]["minbp"], 30)
        self.assertEqual(s["a"]["playcount"], 15)
        self.assertEqual(s["a"]["clearcount"], 2)
        self.assertEqual(s["a"]["date"], 2000)
        self.assertEqual(s["b"]["playcount"], 3)

    def test_load_scores_since_reads_all_modes_of_changed_charts(self):
        db = self.make_score([
            ("a", 0, 4, 0, 0, 0, 0, 30, 10, 2, 1000),
            ("a", 1, 1, 0, 0, 0, 0, 300, 5, 0, 2000),
            ("b", 0, 1, 0, 0, 0, 0, 500, 3, 0, 500),
        ])
        s = localdb.load_scores(db, since=1500)
        self.assertEqual(set(s), {"a"})
        self.assertEqual(s["a"]["clear"], 4)  # 新しい行（mode 1）より良い mode 0 のランプを使う
        self.assertEqual(s["a"]["playcount"], 15)

    def test_db_is_opened_read_only(self):
        db = self.make_score([])
        con = localdb._connect(db)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("insert into score (sha256) values ('x')")
        con.close()

    def test_load_scorelog(self):
        self.assertEqual(localdb.load_scorelog(str(self.dir / "none.db")), [])
        path = self.dir / "scorelog.db"
        con = sqlite3.connect(path)
        con.execute("create table scorelog (sha256, mode, clear, oldclear, score, oldscore, combo, oldcombo,"
                    " minbp, oldminbp, date)")
        con.executemany("insert into scorelog values (?,?,?,?,?,?,?,?,?,?,?)", [
            ("a", 0, 4, 1, 0, 0, 0, 0, 0, 0, 300),
            ("b", 0, 1, 0, 0, 0, 0, 0, 0, 0, 100),
        ])
        con.commit()
        con.close()
        logs = localdb.load_scorelog(str(path))
        self.assertEqual([r["sha256"] for r in logs], ["b", "a"])  # 古い順
        self.assertEqual(logs[1]["oldclear"], 1)
        self.assertEqual([r["sha256"] for r in localdb.load_scorelog(str(path), since=200)], ["a"])


if __name__ == "__main__":
    unittest.main()
