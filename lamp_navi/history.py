"""scorelog.db のランプ更新の履歴（今日の成果、週ごとの更新数）。"""
from datetime import datetime, timedelta

from .analysis import lamp_name

DAY_START_HOUR = 5  # 日付の変わり目（深夜のプレーを前の日に入れる）
WEEKS = 8           # 週ごとの更新数を出す週の数
TODAY_MAX = 30      # 今日の成果に並べる最大の件数


def day_start(ts, hour=DAY_START_HOUR):
    """ts を含む「プレーの 1 日」の始まり（hour 時）の UNIX 時刻。"""
    dt = datetime.fromtimestamp(ts)
    base = dt.replace(hour=hour, minute=0, second=0, microsecond=0)
    if dt < base:
        base -= timedelta(days=1)
    return base


class LampHistory:
    """scorelog の行から、自己ベストのランプが上がったときだけを拾って持っておく。

    scorelog は mode（LN／CN など）ごとに oldclear を持つので、譜面ごとにそれまでの一番良いランプを覚え、
    それを超えたときだけを更新として数える。
    """

    def __init__(self):
        self.best = {}      # sha256 -> それまでの一番良いランプ
        self.updates = []   # {"sha256", "date", "old", "new"}（古い順）
        self.last_date = 0

    def add(self, logs):
        for r in sorted(logs, key=lambda r: r["date"]):
            sha = r["sha256"]
            prev = max(self.best.get(sha, 0), r["oldclear"] or 0)
            new = r["clear"] or 0
            if new > prev:
                self.updates.append({"sha256": sha, "date": r["date"], "old": prev, "new": new})
            self.best[sha] = max(prev, new)
            self.last_date = max(self.last_date, r["date"])

    def summary(self, by_sha, active=(), now=None):
        """表にある譜面のランプ更新をまとめる。by_sha は sha256 -> [Chart]。"""
        now = now if now is not None else datetime.now().timestamp()
        today0 = day_start(now)
        rows = []
        for u in self.updates:
            charts = by_sha.get(u["sha256"])
            if not charts:
                continue  # 表にない譜面は数えない
            # 名前を出す譜面：提案に使っている表を優先し、その中で一番高いレベル
            c = max(charts, key=lambda x: (x.table in active, x.lv or 0))
            rows.append((u, c))

        def count(since, until=None):
            sel = [(u, c) for u, c in rows if u["date"] >= since.timestamp()
                   and (until is None or u["date"] < until.timestamp())]
            return {"n": len(sel), "easy": sum(1 for u, _ in sel if u["old"] < 4 <= u["new"])}

        today = [(u, c) for u, c in rows if u["date"] >= today0.timestamp()]
        weeks = []
        for i in range(WEEKS):
            end = today0 + timedelta(days=1 - 7 * i)
            start = end - timedelta(days=7)
            w = count(start, end)
            w["label"] = f"{start.month}/{start.day}〜{(end - timedelta(days=1)).month}/{(end - timedelta(days=1)).day}"
            weeks.append(w)
        last = rows[-1][0]["date"] if rows else None
        return {
            "today": [{"time": datetime.fromtimestamp(u["date"]).strftime("%H:%M"), "label": c.label, "name": c.name,
                       "table": c.table, "old": lamp_name(u["old"]), "new": lamp_name(u["new"]), "new_value": u["new"]}
                      for u, c in reversed(today[-TODAY_MAX:])],
            "counts": {"today": count(today0), "week": count(today0 - timedelta(days=6)),
                       "month": count(today0 - timedelta(days=29))},
            "weeks": weeks,  # 新しい週から
            "last": datetime.fromtimestamp(last).strftime("%Y/%m/%d") if last else None,
            "day_start_hour": DAY_START_HOUR,
        }
