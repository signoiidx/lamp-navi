"""データの読み込み、score.db の監視、プレー直後のフィードバック。"""
import os
import threading
import time
from datetime import datetime

from . import bmsir, delta, localdb
from .analysis import STUCK_FAILS, Chart, Profile, build_menu, lamp_name, suggest_next
from .history import LampHistory
from .config import TABLE_LABELS, TABLE_NAMES

SWITCH_AFTER = 1  # 同じ譜面で更新なしがこの回数続いたら別の譜面をすすめる
DROP_AFTER = 2  # 同じ譜面で更新なしがこの回数続いたら同じタイプで1つ下のレベルをすすめる


class Navigator:
    def __init__(self, cfg, log=print):
        self.cfg, self.log = cfg, log
        self.lock = threading.RLock()
        self.charts = []          # 全表の Chart
        self.by_sha = {}          # sha256 -> [Chart]（同じ譜面が複数の表にあることがある）
        self.profiles = []
        self.active = list(cfg["tables"])  # 提案に使う表（画面のチェックボックスで切り替える）
        self.menu = []
        self.shown = set()        # 作り直しの前にメニューに出した譜面の md5（作り直しで別の譜面を選ぶため）
        self.events = []
        self.next_up = None
        self.session_start = time.time()
        self.session_plays = {}   # md5 -> {"plays": n, "no_update": n}
        self.snapshot = {}
        self.last_date = 0
        self.score_mtime = None
        self.history = LampHistory()  # scorelog.db のランプ更新
        self.log_mtime = None
        self.loaded_at = None
        self.delta_status = None

    # ---- 読み込み ----
    def load(self):
        cfg = self.cfg
        charts = []
        for t in cfg["tables"]:
            for row in bmsir.player_lamps(cfg["bmsir_player_id"], t, cfg["table_refresh_hours"], self.log):
                charts.append(Chart(t, row["md5"], row["level"], row["ir_lamp"]))
        md5s = {c.md5 for c in charts}
        songs = localdb.load_songs(cfg["songdata_db"], md5s)
        missing = [m for m in md5s if m not in songs]
        remote = bmsir.chart_info(missing, self.log) if missing else {}
        for c in charts:
            s = songs.get(c.md5) or remote.get(c.md5)
            if s:
                c.title, c.subtitle, c.notes = s["title"], s["subtitle"], s["notes"]
                c.min_bpm, c.max_bpm = s["min_bpm"], s["max_bpm"]
                c.sha256 = s.get("sha256")
        deltas, delta_status = delta.load(cfg["delta_csv"], self.log)
        for c in charts:
            c.delta = deltas.get(c.md5.lower()) if c.md5 else None
        if deltas:
            hit = sum(1 for c in charts if c.delta)
            owned = sum(1 for c in charts if c.owned)
            hit_owned = sum(1 for c in charts if c.owned and c.delta)
            delta_status["table_charts"], delta_status["table_hits"] = len(charts), hit
            self.log(f"[info] Delta System: 表の {hit}/{len(charts)} 譜面（所持 {hit_owned}/{owned}）に傾向値あり")
        scores = localdb.load_scores(cfg["score_db"])
        history = LampHistory()
        try:
            history.add(localdb.load_scorelog(cfg["scorelog_db"]))
        except Exception as e:  # 履歴は表示だけなので、読めなくても提案は続ける
            self.log(f"[warn] scorelog.db を読めませんでした: {e}")
        by_sha = {}
        for c in charts:
            if c.sha256:
                by_sha.setdefault(c.sha256, []).append(c)
                self._apply(c, scores.get(c.sha256))
        with self.lock:
            self.charts, self.by_sha, self.snapshot = charts, by_sha, scores
            self.last_date = max((s["date"] for s in scores.values()), default=0)
            self.profiles = [Profile(t, [c for c in charts if c.table == t]) for t in cfg["tables"]]
            self.active = [t for t in cfg["tables"] if t in self.active]
            self.menu = build_menu(self._active_profiles(), cfg["menu_size"], noplay_slots=cfg["noplay_slots"])
            self.shown = {m["md5"] for m in self.menu}
            self.loaded_at = time.time()
            self.delta_status = delta_status
            self.history = history
        try:
            self.score_mtime = os.path.getmtime(cfg["score_db"])
        except OSError:
            pass
        try:
            self.log_mtime = os.path.getmtime(cfg["scorelog_db"])
        except OSError:
            pass
        in_table = sum(1 for u in history.updates if u["sha256"] in by_sha)
        self.log(f"[info] scorelog.db: ランプ更新 {len(history.updates)} 件（表の譜面 {in_table} 件）")
        owned = sum(1 for c in charts if c.owned)
        self.log(f"[info] 読み込み完了: {len(charts)} 譜面（所持 {owned}）、メニュー {len(self.menu)} 曲")

    @staticmethod
    def _apply(c, s):
        if not s:
            return
        c.local_lamp, c.ex, c.minbp, c.playcount, c.date = s["clear"], s["ex"], s["minbp"], s["playcount"], s["date"]
        c.clearcount = s.get("clearcount")

    # ---- 監視 ----
    def poll(self):
        self._poll_scores()
        self._poll_log()

    def _poll_scores(self):
        try:
            m = os.path.getmtime(self.cfg["score_db"])
        except OSError:
            return
        if m == self.score_mtime:
            return
        self.score_mtime = m
        changed = localdb.load_scores(self.cfg["score_db"], since=self.last_date)
        for sha, s in sorted(changed.items(), key=lambda kv: kv[1]["date"]):
            self._on_play(sha, s)

    def _poll_log(self):
        try:
            m = os.path.getmtime(self.cfg["scorelog_db"])
        except OSError:
            return
        if m == self.log_mtime:
            return
        self.log_mtime = m
        logs = localdb.load_scorelog(self.cfg["scorelog_db"], since=self.history.last_date)
        with self.lock:
            self.history.add(logs)

    def watch_forever(self):
        while True:
            try:
                self.poll()
            except Exception as e:  # 監視は止めない
                self.log(f"[warn] 監視中のエラー: {e}")
            time.sleep(self.cfg["poll_seconds"])

    def _on_play(self, sha, new):
        with self.lock:
            old = self.snapshot.get(sha) or {"clear": 0, "ex": 0, "minbp": None, "playcount": 0, "date": 0}
            self.snapshot[sha] = new
            self.last_date = max(self.last_date, new["date"])
            charts = self.by_sha.get(sha, [])
            for c in charts:
                self._apply(c, new)  # 対象外の表の譜面も、推定のためにランプは反映しておく
            ev = self._feedback([c for c in charts if c.table in self.active], old, new)
            self.events.insert(0, ev)
            del self.events[30:]
            self.log(f"[play] {ev['title']} : {ev['result']}")

    def _feedback(self, charts, old, new):
        when = datetime.fromtimestamp(new["date"]).strftime("%H:%M")
        if not charts:
            return {"time": when, "in_table": False, "title": "表外の譜面", "result": "記録を更新しました"
                    if new["clear"] > old["clear"] or new["ex"] > old["ex"] else "プレーしました",
                    "comment": "対象にしている難易度表にない譜面なので、提案は前のままです。", "next": self.next_up}
        c = max(charts, key=lambda x: x.lv or 0)
        sp = self.session_plays.setdefault(c.md5, {"plays": 0, "no_update": 0})
        sp["plays"] += 1
        lamp_up = new["clear"] > old["clear"]
        ex_up = new["ex"] - old["ex"] if old["ex"] else 0
        bp_down = (old["minbp"] - new["minbp"]) if old["minbp"] not in (None, 2147483647) and new["minbp"] is not None else 0
        parts = []
        if lamp_up:
            parts.append(f"ランプ更新 {lamp_name(old['clear'])} → {lamp_name(new['clear'])}")
        if ex_up > 0:
            parts.append(f"EX +{ex_up}")
        if bp_down > 0:
            parts.append(f"BP -{bp_down}（{new['minbp']}）")
        updated = bool(parts)
        sp["no_update"] = 0 if updated else sp["no_update"] + 1
        result = "、".join(parts) if parts else f"更新なし（起動してから {sp['plays']} 回目）"

        item = next((m for m in self.menu if m["md5"] == c.md5), None)
        switch = sp["no_update"] >= SWITCH_AFTER
        drop = sp["no_update"] >= DROP_AFTER
        if item:
            item["lamp"], item["lamp_value"] = lamp_name(c.lamp), c.lamp
            item["done"] = c.lamp >= item["target_value"]
            item["plays"] = sp["plays"]
        if item and item["done"] and lamp_up:
            comment = f"メニューの目標（{item['target']}）を達成。次に進みましょう。"
        elif lamp_up:
            comment = "前進です。この調子でもう一度か、同じタイプの別譜面へ。"
        elif updated:
            comment = "スコアは伸びています。ランプまでもう少し。"
        elif drop:
            comment = f"{sp['no_update']} 回続けて更新なし。いったん同じタイプで1つ下のレベルを挟みましょう。"
        elif switch:
            comment = "更新なし。別の譜面に切り替えて、あとでまた戻ってきましょう。"
        else:
            comment = "同じくらいのレベルの別譜面で気分を変えるのもあり。"
        if not lamp_up and c.lamp < 4 and c.fails >= STUCK_FAILS:
            comment += f"（これまで {c.fails} 回クリアできていない譜面です。今日はほかの譜面に時間を使うのもあり）"
        exclude = {m["md5"] for m in self.menu if m.get("done")}
        if item and item.get("done"):
            self.next_up = self._next_from_menu(c)
        elif item and not switch:
            self.next_up = item  # スコアが伸びているメニューの譜面はもう一度
        elif item and not drop:
            self.next_up = self._next_from_menu(c)  # 1回更新なしならメニューの次の譜面へ
        else:
            self.next_up = None
        if self.next_up is None:
            self.next_up = suggest_next(self._active_profiles(), c, stuck=drop, exclude=exclude)
        return {"time": when, "in_table": True, "title": f"{c.label} {c.name}", "chart": c.to_dict(),
                "result": result, "lamp_up": lamp_up, "comment": comment, "next": self.next_up}

    def _next_from_menu(self, played):
        """メニューで、いまの譜面より後ろにある未達成の譜面（最後まで行ったら先頭へ）。"""
        idx = next((i for i, m in enumerate(self.menu) if m["md5"] == played.md5), -1)
        order = self.menu[idx + 1:] + self.menu[:idx + 1]
        return next((m for m in order if not m.get("done") and m["md5"] != played.md5), None)

    # ---- 表示用 ----
    def state(self):
        with self.lock:
            return {
                "loaded_at": self.loaded_at,
                "session_start": self.session_start,
                "menu": self.menu,
                "events": self.events[:10],
                "next": self.next_up,
                "tables": [{"id": t, "name": TABLE_NAMES.get(t, t), "label": TABLE_LABELS.get(t, t),
                            "active": t in self.active} for t in self.cfg["tables"]],
                "profiles": [p.summary() for p in self._active_profiles()],
                "delta": self.delta_status,
                "history": self.history.summary(self.by_sha, self.active),
            }

    def rebuild_menu(self, reroll=True):
        """達成済みを除いてメニューを作り直す。reroll なら、これまでに出した譜面より別の譜面を先に選ぶ。"""
        with self.lock:
            done = {m["md5"] for m in self.menu if m.get("done")}
            if reroll:
                self.shown |= {m["md5"] for m in self.menu}
            else:
                self.shown = set()
            menu = build_menu(self._active_profiles(), self.cfg["menu_size"], exclude=done,
                              noplay_slots=self.cfg["noplay_slots"], avoid=self.shown)
            new = {m["md5"] for m in menu}
            if reroll and new <= self.shown:
                # 候補を出し切ったら履歴を空にして、最初の並びから出し直す
                self.shown = set()
                menu = build_menu(self._active_profiles(), self.cfg["menu_size"], exclude=done,
                                  noplay_slots=self.cfg["noplay_slots"])
                new = {m["md5"] for m in menu}
            self.shown |= new
            self.menu = menu

    def _active_profiles(self):
        return [p for p in self.profiles if p.table in self.active]

    def set_active_tables(self, tables):
        """提案に使う表を切り替えて、メニューと次の1曲を作り直す。"""
        with self.lock:
            self.active = [t for t in self.cfg["tables"] if t in set(tables)]
            if self.next_up and self.next_up["table"] not in self.active:
                self.next_up = None
            self.rebuild_menu(reroll=False)
