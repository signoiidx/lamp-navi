"""テスト用の譜面データを作る。"""
from itertools import count

from lamp_navi.analysis import Chart

_ids = count()


def chart(table="official", level=1, lamp=0, notes=2000, bpm=150, local=None, minbp=None,
          playcount=None, clearcount=None, owned=True, ir=None):
    """lamp は ir_lamp と local_lamp の両方に入れる（local / ir で個別に指定もできる）。"""
    n = next(_ids)
    c = Chart(table, f"md5_{n:05d}", str(level), lamp if ir is None else ir)
    c.title = f"song{n}"
    c.notes, c.min_bpm, c.max_bpm = notes, bpm, bpm
    c.local_lamp = lamp if local is None else local
    c.minbp, c.playcount, c.clearcount = minbp, playcount, clearcount
    if owned:
        c.sha256 = f"sha_{n:05d}"
    return c


def ladder(clear_until=4, frontier=5, top=8, per_level=10, table="official"):
    """1〜clear_until は全部 NORMAL、frontier は 3 割だけ EASY、それより上は FAILED の表。"""
    cs = []
    for lv in range(1, top + 1):
        for i in range(per_level):
            if lv <= clear_until:
                lamp = 5
            elif lv == frontier:
                lamp = 4 if i < 3 else 1
            else:
                lamp = 1
            cs.append(chart(table, lv, lamp, notes=1500 + 50 * i))
    return cs
