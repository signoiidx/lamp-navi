"""beatoraja の songdata.db / score.db を読み取り専用で読む。"""
import sqlite3
import time
from pathlib import Path


def _connect(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5)


def _retry(fn, tries=5):
    for i in range(tries):
        try:
            return fn()
        except sqlite3.OperationalError:  # beatoraja が書き込み中
            if i == tries - 1:
                raise
            time.sleep(0.5)


def load_songs(songdata_db, md5s):
    md5s = list(md5s)
    out = {}

    def run():
        con = _connect(songdata_db)
        try:
            for i in range(0, len(md5s), 500):
                chunk = md5s[i:i + 500]
                q = ("select md5, sha256, title, subtitle, notes, minbpm, maxbpm from song where md5 in (%s)"
                     % ",".join("?" * len(chunk)))
                for md5, sha, title, sub, notes, mn, mx in con.execute(q, chunk):
                    out.setdefault(md5, {"sha256": sha, "title": title, "subtitle": sub,
                                         "notes": notes, "min_bpm": mn, "max_bpm": mx})
        finally:
            con.close()
    _retry(run)
    return out


def ex_score(r):
    return (r["epg"] + r["lpg"]) * 2 + r["egr"] + r["lgr"]


def load_scores(score_db, since=None):
    """sha256 -> 自己ベスト（mode の違いは一番良いランプを採用し、プレー回数は合計する）。

    since を渡すと、date がそれより新しい行のある譜面だけを、mode 違いの行も含めて読み直す。
    """
    def run():
        con = _connect(score_db)
        con.row_factory = sqlite3.Row
        try:
            q = "select sha256, mode, clear, epg, lpg, egr, lgr, minbp, playcount, clearcount, date from score"
            args = ()
            if since is not None:
                q += " where sha256 in (select sha256 from score where date > ?)"
                args = (since,)
            rows = con.execute(q, args).fetchall()
        finally:
            con.close()
        best = {}
        for r in rows:
            cur = {"clear": r["clear"], "ex": ex_score(r), "minbp": r["minbp"],
                   "playcount": r["playcount"] or 0, "clearcount": r["clearcount"] or 0, "date": r["date"]}
            old = best.get(r["sha256"])
            if old is None:
                best[r["sha256"]] = cur
                continue
            if (cur["clear"], cur["date"]) > (old["clear"], old["date"]):
                old, cur = cur, old
                best[r["sha256"]] = old
            old["playcount"] += cur["playcount"]
            old["clearcount"] += cur["clearcount"]
            old["date"] = max(old["date"], cur["date"])
        return best
    return _retry(run)


def load_scorelog(scorelog_db, since=None):
    """scorelog.db の更新履歴（古い順）。ファイルがなければ空のリスト。"""
    if not Path(scorelog_db).exists():
        return []

    def run():
        con = _connect(scorelog_db)
        try:
            q = "select sha256, clear, oldclear, score, oldscore, minbp, oldminbp, date from scorelog"
            args = ()
            if since is not None:
                q += " where date > ?"
                args = (since,)
            q += " order by date"
            keys = ("sha256", "clear", "oldclear", "score", "oldscore", "minbp", "oldminbp", "date")
            return [dict(zip(keys, r)) for r in con.execute(q, args)]
        finally:
            con.close()
    return _retry(run)
