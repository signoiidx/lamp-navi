"""地力の推定、苦手タイプの判定、練習メニューと次の1曲の提案。"""
from statistics import median

from .config import TABLE_LABELS, TABLE_NAMES
from .delta import METRICS

LAMP_NAMES = ["NO PLAY", "FAILED", "ASSIST", "LA", "EASY", "NORMAL", "HARD", "EX-HARD", "FC", "PERFECT", "MAX"]
GAUGE_TARGETS = {4: "EASY", 5: "NORMAL", 6: "HARD"}

NOTE_BINS = [(0, 1800, "〜1800"), (1800, 2200, "1800〜2200"), (2200, 2500, "2200〜2500"), (2500, 99999, "2500〜")]
BPM_BINS = [(0, 150, "BPM150未満"), (150, 180, "BPM150〜180"), (180, 210, "BPM180〜210"), (210, 9999, "BPM210以上")]
TYPE_GAP = 0.15       # 全体よりこれだけクリア率が低い／高い区分を苦手／得意とする
SLIGHT_GAP = 0.08     # 画面で「やや苦手／やや得意」と出す差（判定には使わない）
TYPE_MIN_CHARTS = 6   # 苦手／得意を判定する区分の最低譜面数
DELTA_HIGH = 0.75     # 同じレベルの中でこの割合より上の値を「その傾向が強い」とする
DELTA_MIN_CHARTS = 8  # 同じレベルで傾向値のある譜面がこれより少なければ判定しない
STUCK_FAILS = 10      # クリアできなかったプレーがこの回数以上の未クリア譜面は、何度やっても取れない譜面として後回し
STUCK_PENALTY = 15    # その譜面の点数から引く値
BP_BONUS = 10         # 同じレベル・同じランプで BP が一番少ない譜面に足す値（一番多い譜面からは引く）
BP_GOOD = 0.25        # BP の少ないほうからこの割合までを「惜しい」として理由に出す
BP_MIN_CHARTS = 4     # 同じレベル・同じランプで BP のある譜面がこれより少なければ比べない
NO_BP = 2147483647    # beatoraja が BP なしに入れる値


DELTA_LABELS = {"COMPLEX": "配置が複雑", "POWER": "地力・縦連", "RHYTHM": "リズムが難しい",
                "SCRATCH": "皿が多い", "HOLDING": "ロングノートが多い", "GIMMICK": "ソフラン・停止・地雷"}
TYPE_LABELS = {"〜1800": "ノーツ1800未満", "1800〜2200": "ノーツ1800〜2200", "2200〜2500": "ノーツ2200〜2500",
               "2500〜": "ノーツ2500以上"}
TYPE_LABELS.update({name: name for _, _, name in BPM_BINS})
TYPE_LABELS.update({f"{m}高": v for m, v in DELTA_LABELS.items()})


def type_label(tag):
    """苦手／得意の区分（"2500〜"、"SCRATCH高" など）を画面に出す言葉にする。"""
    return TYPE_LABELS.get(tag, tag)


def lamp_name(v):
    return LAMP_NAMES[v] if 0 <= v < len(LAMP_NAMES) else str(v)


def _bin(value, bins):
    if value is None:
        return None
    for lo, hi, name in bins:
        if lo <= value < hi:
            return name
    return None


def _lv(level):
    try:
        return float(level)
    except (TypeError, ValueError):
        return None


class Chart:
    __slots__ = ("md5", "sha256", "table", "level", "lv", "title", "subtitle", "notes", "min_bpm", "max_bpm",
                 "ir_lamp", "local_lamp", "ex", "minbp", "playcount", "clearcount", "date", "delta", "delta_tags")

    def __init__(self, table, md5, level, ir_lamp):
        self.table, self.md5, self.level, self.ir_lamp = table, md5, level, ir_lamp
        self.lv = _lv(level)
        self.sha256 = self.title = self.subtitle = self.notes = self.min_bpm = self.max_bpm = None
        self.local_lamp = self.ex = self.minbp = self.playcount = self.clearcount = self.date = None
        self.delta = None       # Delta System の傾向値 {指標: 値}（CSV がなければ None）
        self.delta_tags = ()    # 同じ表・同じレベルの中で強い傾向（例: "SCRATCH高"）。Profile が付ける

    @property
    def lamp(self):
        return max(self.ir_lamp or 0, self.local_lamp or 0)

    @property
    def fails(self):
        """クリアできなかったプレーの回数（score.db の playcount - clearcount、mode 違いの合計）。"""
        return max(0, (self.playcount or 0) - (self.clearcount or 0))

    @property
    def bp_rate(self):
        """ノーツ数あたりの BP（score.db の minbp。途中で落ちたプレーは残りのノーツも BP に入る）。"""
        if self.minbp is None or self.minbp >= NO_BP or not self.notes:
            return None
        return self.minbp / self.notes

    @property
    def owned(self):
        return self.sha256 is not None

    @property
    def soflan(self):
        return self.min_bpm is not None and self.max_bpm is not None and self.max_bpm - self.min_bpm > 5

    @property
    def bpm(self):
        """BPM固定ならその値。ソフランなら None（ギミックの極端な値があるため）。"""
        if self.soflan:
            return None
        return self.max_bpm or self.min_bpm

    @property
    def bpm_text(self):
        if self.min_bpm is None and self.max_bpm is None:
            return "?"
        if not self.soflan:
            return str(self.bpm)
        hi = self.max_bpm if self.max_bpm <= 999 else "999+"
        return f"{self.min_bpm}〜{hi}"

    @property
    def note_bin(self):
        return _bin(self.notes, NOTE_BINS)

    @property
    def bpm_bin(self):
        return None if self.soflan else _bin(self.bpm, BPM_BINS)

    @property
    def tags(self):
        """苦手／得意の判定に使うタイプ（ノーツ数・BPM の区分と、Delta System の強い傾向）。"""
        return [t for t in (self.note_bin, self.bpm_bin) if t] + list(self.delta_tags)

    @property
    def label(self):
        return f"{TABLE_LABELS.get(self.table, self.table + ' ')}{self.level}"

    @property
    def name(self):
        t = self.title or "(曲名不明)"
        if self.subtitle:
            t += " " + self.subtitle
        return t

    def to_dict(self):
        return {
            "md5": self.md5, "table": self.table, "label": self.label, "name": self.name,
            "notes": self.notes, "bpm": self.bpm_text, "soflan": self.soflan, "owned": self.owned,
            "lamp": lamp_name(self.lamp), "lamp_value": self.lamp,
            "ex": self.ex, "minbp": self.minbp, "playcount": self.playcount, "fails": self.fails,
            "delta": self.delta, "delta_tags": list(self.delta_tags), "tags": self.tags,
        }


class Profile:
    """1つの難易度表についての実力の推定。"""

    def __init__(self, table, charts):
        self.table = table
        self.charts = [c for c in charts if c.lv is not None]
        levels = sorted({c.lv for c in self.charts})
        self.levels = []
        for lv in levels:
            cs = [c for c in self.charts if c.lv == lv]
            played = [c for c in cs if c.lamp >= 1]
            row = {"lv": lv, "label": cs[0].label, "total": len(cs), "played": len(played)}
            for g in (4, 5, 6):
                row[GAUGE_TARGETS[g]] = sum(1 for c in played if c.lamp >= g)
            row["notes_median"] = median([c.notes for c in cs if c.notes] or [0])
            self.levels.append(row)
        self._tag_delta(levels)
        self.bp_rank = self._rank_bp()
        self.frontier = {g: self._frontier(g) for g in (4, 5, 6)}
        self.overall = None  # 苦手／得意の判定に使った範囲の EASY 以上の割合
        self.pool_range = None  # 判定に使ったレベルの範囲 (下, 上) とプレー済み譜面数
        self.pool_n = 0
        self.weak, self.strong, self.type_stats = self._types()

    def _tag_delta(self, levels):
        """傾向値はレベルが上がるほど全体に高くなるので、同じレベルの中での上位を「その傾向が強い」とする。"""
        for lv in levels:
            cs = [c for c in self.charts if c.lv == lv and c.delta]
            if len(cs) < DELTA_MIN_CHARTS:
                continue
            tags = {id(c): [] for c in cs}
            for m in METRICS:
                vals = sorted(c.delta[m] for c in cs)
                cut = vals[min(len(vals) - 1, int(len(vals) * DELTA_HIGH))]
                for c in cs:
                    if c.delta[m] > 0 and c.delta[m] >= cut:
                        tags[id(c)].append(f"{m}高")
            for c in cs:
                c.delta_tags = tuple(tags[id(c)])

    def _rank_bp(self):
        """同じレベル・同じランプの譜面の中での BP の少なさ。id(chart) -> (ランプ, 0〜1、0 が一番少ない)。

        minbp は score.db のものなので、ランプも score.db のもの（local_lamp）と同じ譜面だけで比べる。
        """
        groups = {}
        for c in self.charts:
            if c.lamp >= 1 and c.local_lamp == c.lamp and c.bp_rate is not None:
                groups.setdefault((c.lv, c.lamp), []).append(c)
        rank = {}
        for (_, lamp), cs in groups.items():
            if len(cs) < BP_MIN_CHARTS:
                continue
            rates = sorted(c.bp_rate for c in cs)
            for c in cs:
                below = sum(1 for r in rates if r < c.bp_rate)
                rank[id(c)] = (lamp, below / (len(cs) - 1))
        return rank

    def bp_pct(self, c):
        """c の BP の少なさ（0 が一番少ない）。比べられないとき、ランプがその後変わったときは None。"""
        r = self.bp_rank.get(id(c))
        return r[1] if r and r[0] == c.lamp else None

    def _frontier(self, gauge, threshold=0.6, min_played=5):
        """そのゲージでのクリア率が threshold を下回る最初のレベル。"""
        name = GAUGE_TARGETS[gauge]
        last = None
        for row in self.levels:
            if row["played"] < min_played:
                continue
            last = row["lv"]
            if row[name] / row["played"] < threshold:
                return row["lv"]
        return (last + 1) if last is not None else None

    def _types(self):
        f = self.frontier[4]
        if f is None:
            return set(), set(), []
        pool = [c for c in self.charts if f - 2 <= c.lv <= f + 1 and c.lamp >= 1]
        if len(pool) < 10:
            return set(), set(), []
        overall = sum(c.lamp >= 4 for c in pool) / len(pool)
        self.overall = round(overall, 2)
        self.pool_range, self.pool_n = (f - 2, f + 1), len(pool)
        weak, strong, stats = set(), set(), []
        groups = [("ノーツ数", name, lambda c, n=name: c.note_bin == n) for _, _, name in NOTE_BINS]
        groups += [("BPM", name, lambda c, n=name: c.bpm_bin == n) for _, _, name in BPM_BINS]
        groups += [("傾向", f"{m}高", lambda c, t=f"{m}高": t in c.delta_tags) for m in METRICS]
        for kind, name, match in groups:
            cs = [c for c in pool if match(c)]
            if not cs:
                continue
            rate = sum(c.lamp >= 4 for c in cs) / len(cs)
            gap = rate - overall
            judge = None
            if len(cs) >= TYPE_MIN_CHARTS:
                judge = ("weak" if gap <= -TYPE_GAP else "strong" if gap >= TYPE_GAP else
                         "slight_weak" if gap <= -SLIGHT_GAP else "slight_strong" if gap >= SLIGHT_GAP else None)
            if judge == "weak":
                weak.add(name)
            elif judge == "strong":
                strong.add(name)
            row = {"kind": kind, "bin": name, "label": type_label(name), "n": len(cs), "rate": round(rate, 2),
                   "judge": judge, "examples": []}
            if judge in ("weak", "slight_weak"):
                # 苦手の例：取れていない譜面を、低いレベルから
                ex = sorted((c for c in cs if c.lamp < 4), key=lambda c: (c.lv, -c.lamp))
            elif judge in ("strong", "slight_strong"):
                # 得意の例：取れている譜面を、高いレベルから
                ex = sorted((c for c in cs if c.lamp >= 4), key=lambda c: (-c.lv, -c.lamp))
            else:
                ex = []
            row["examples"] = [{"label": c.label, "name": c.name, "lamp": lamp_name(c.lamp)} for c in ex[:3]]
            stats.append(row)
        return weak, strong, stats

    def is_weak(self, c):
        return any(t in self.weak for t in c.tags)

    def is_strong(self, c):
        return any(t in self.strong for t in c.tags)

    def level_median_notes(self, lv):
        for row in self.levels:
            if row["lv"] == lv:
                return row["notes_median"]
        return 0

    def summary(self):
        lab = TABLE_LABELS.get(self.table, self.table)
        fr = {GAUGE_TARGETS[g]: (f"{lab}{_fmt(v)}" if v is not None else "-") for g, v in self.frontier.items()}
        rng = None
        if self.pool_range:
            lo, hi = (max(v, min(r["lv"] for r in self.levels)) for v in self.pool_range)
            rng = {"from": f"{lab}{_fmt(lo)}", "to": f"{lab}{_fmt(hi)}", "n": self.pool_n}
        return {"table": self.table, "name": TABLE_NAMES.get(self.table, self.table), "frontier": fr,
                "weak": sorted(self.weak), "strong": sorted(self.strong),
                "type_stats": self.type_stats, "overall": self.overall, "range": rng,
                "type_labels": {t: type_label(t) for t in TYPE_LABELS},
                "gap": round(TYPE_GAP * 100), "min_charts": TYPE_MIN_CHARTS, "levels": self.levels}


def _fmt(v):
    return str(int(v)) if float(v).is_integer() else str(v)


# ---- 候補づくり ---------------------------------------------------------------

LAMP_BONUS = {3: 30, 2: 25, 1: 15, 0: 10}  # NO PLAY も未クリアの譜面に混ざるように少し足す


def _adjust(profile, c):
    """初見以外の枠の点数の足し引きと、理由に足す言葉。

    - 同じレベル・同じランプの中で BP が少ない譜面（あと少しで取れそうな譜面）を先に
    - クリアできなかったプレーが STUCK_FAILS 回以上の未クリア譜面（何度やっても取れない譜面）を後に
    """
    adj, notes = 0.0, []
    pct = profile.bp_pct(c)
    if pct is not None:
        adj += BP_BONUS * (1 - 2 * pct)
        if pct <= BP_GOOD:
            notes.append(f"惜しい: BP {c.minbp}")
    if c.lamp < 4 and c.fails >= STUCK_FAILS:
        adj -= STUCK_PENALTY
        notes.append(f"これまで {c.fails} 回クリアならず、後回し")
    return adj, "".join(f"（{n}）" for n in notes)


def candidates(profile):
    """(chart, target_lamp, category, score, reason) のリスト。"""
    out = []
    fe, fn, fh = (profile.frontier[g] for g in (4, 5, 6))
    for c in profile.charts:
        if not c.owned:
            continue  # 持っていない譜面は今すぐ遊べないので外す
        med = profile.level_median_notes(c.lv) or (c.notes or 0)
        notes_pen = ((c.notes or med) - med) / 50.0
        weak = profile.is_weak(c)
        tags = [type_label(t) for t in c.tags if t in profile.weak]
        good = [type_label(t) for t in c.tags if t in profile.strong]
        adj, extra = _adjust(profile, c)
        if fe is not None and c.lamp == 0 and fe - 2 <= c.lv <= fe + 3:
            # 未プレイ：境目に近いほど、ノーツが少ないほど、得意タイプほど先に
            s = 40 - 6 * abs(c.lv - fe) - notes_pen + (8 if profile.is_strong(c) else 0) - (8 if weak else 0)
            where = "地力の範囲" if c.lv < fe else ("境目のレベル" if c.lv == fe else "少し上のレベル")
            why = f"未プレイ。{where}の初見" + (f"（得意: {'・'.join(good)}）" if good else "") + \
                  (f"（苦手: {'・'.join(tags)}）" if tags else "")
            out.append((c, 4, "初見", s, why))
        # 未プレイ（NO PLAY）の譜面も、範囲に入れば初見以外の枠の候補にする（メニューには1回だけ入る）
        if fe is not None and c.lamp < 4 and fe - 3 <= c.lv <= fe - 1:
            s = 50 + LAMP_BONUS.get(c.lamp, 0) + 5 * (c.lv - fe) - notes_pen + adj
            cat = "苦手克服" if weak else "地力"
            why = f"{lamp_name(c.lamp)} → EASY。地力の範囲内" + (f"（苦手: {'・'.join(tags)}）" if tags else "") + extra
            out.append((c, 4, cat, s, why))
        elif fe is not None and c.lamp < 4 and fe <= c.lv <= fe + 1 and not weak:
            s = 20 + LAMP_BONUS.get(c.lamp, 0) + (10 if profile.is_strong(c) else 0) - notes_pen * 1.5 + adj
            why = f"{lamp_name(c.lamp)} → EASY。少し上の挑戦枠" + (f"（得意: {'・'.join(good)}）" if good else "") + extra
            out.append((c, 4, "挑戦", s, why))
        elif fn is not None and c.lamp == 4 and fn - 3 <= c.lv <= fn:
            s = 40 + 5 * (c.lv - fn) - notes_pen + (10 if weak else 0) + adj
            cat = "苦手克服" if weak else "ゲージ上げ"
            why = "EASY → NORMAL。ノマゲ完走で体力をつける" + (f"（苦手: {'・'.join(tags)}）" if tags else "") + extra
            out.append((c, 5, cat, s, why))
        elif fh is not None and c.lamp == 5 and fh - 3 <= c.lv <= fh:
            s = 30 + 5 * (c.lv - fh) - notes_pen + adj
            out.append((c, 6, "ウォームアップ", s, "NORMAL → HARD。アップ兼ハード埋め" + extra))
    return out


MENU_PLAN = [("ウォームアップ", 1), ("ゲージ上げ", 1), ("地力", 3), ("苦手克服", 2), ("挑戦", 1), ("初見", 2)]


def build_menu(profiles, size=8, exclude=(), noplay_slots=2, avoid=()):
    """avoid の譜面は各枠の後ろに回す（作り直すときに、前に出した譜面より別の譜面を先に選ぶ）。"""
    cands = []
    for p in profiles:
        cands += candidates(p)
    by_cat = {}
    for item in sorted(cands, key=lambda x: (x[0].md5 in avoid, -x[3])):
        if item[0].md5 in exclude:
            continue
        by_cat.setdefault(item[2], []).append(item)
    menu, used = [], set()

    def take(cat, n):
        for item in by_cat.get(cat, []):
            if n <= 0:
                break
            if item[0].md5 in used:
                continue
            used.add(item[0].md5)
            menu.append(item)
            n -= 1
        return n

    # 初見枠は表ごとに1曲ずつ回して、偏らないようにする
    noplay = by_cat.pop("初見", [])
    per_table = {}
    for item in noplay:
        per_table.setdefault(item[0].table, []).append(item)
    rr = []
    while any(per_table.values()):
        for t in list(per_table):
            if per_table[t]:
                rr.append(per_table[t].pop(0))
    by_cat["初見"] = rr

    plan = [(cat, noplay_slots if cat == "初見" else n) for cat, n in MENU_PLAN]
    size += noplay_slots
    left = 0
    for cat, n in plan:
        if cat != "初見":
            left += take(cat, n)
    take("初見", noplay_slots)
    for cat in ("地力", "苦手克服", "ゲージ上げ", "ウォームアップ", "挑戦"):
        if left <= 0 or len(menu) >= size:
            break
        left = take(cat, left)
    order = {cat: i for i, (cat, _) in enumerate(MENU_PLAN)}
    menu.sort(key=lambda x: (order.get(x[2], 9), x[0].lv))
    return [menu_item(*m) for m in menu[:size]]


def menu_item(c, target, cat, score, why):
    d = c.to_dict()
    d.update({"target": GAUGE_TARGETS[target], "target_value": target, "category": cat, "reason": why,
              "score": round(score, 1)})
    return d


def suggest_next(profiles, played, stuck=False, exclude=()):
    """直前にプレーした譜面に合わせた次の1曲。"""
    prof = next((p for p in profiles if p.table == played.table), None)
    if prof is None:
        return None
    pool = [x for x in candidates(prof) if x[0].md5 != played.md5 and x[0].md5 not in exclude]
    if not pool:
        return None
    played_tags = set(played.tags)
    same_type = lambda c: len(played_tags.intersection(c.tags))
    if stuck:
        # 詰まったら、同じタイプで1つ下のレベルに戻す
        pool = [x for x in pool if x[0].lv <= played.lv - 1] or pool
        key = lambda x: (-same_type(x[0]), -(x[0].lv), -x[3])
    else:
        pool = [x for x in pool if played.lv - 1 <= x[0].lv <= played.lv + 1] or pool
        key = lambda x: (-same_type(x[0]), -x[3])
    return menu_item(*sorted(pool, key=key)[0])
