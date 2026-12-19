"""BMS-IR 公開API（読み取り専用、キー不要）。"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import CACHE_DIR

BASE = "https://www.bms-ir.org/new/api/v1/public/"
UA = "lamp-navi/0.1"

IR_LAMPS = {
    "NO PLAY": 0, "FAILED": 1, "ASSIST EASY": 2, "LIGHT ASSIST": 3, "EASY": 4,
    "CLEAR": 5, "HARD": 6, "EX HARD": 7, "FULL COMBO": 8, "P-A": 9, "MAX": 10,
}


def _get(endpoint, params, retries=3):
    url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries:
                time.sleep(int(e.headers.get("Retry-After", "10")))
                continue
            body = e.read().decode("utf-8", "replace")
            raise RuntimeError(f"BMS-IR {endpoint} {e.code}: {body[:200]}") from e


def _cache_read(name):
    p = CACHE_DIR / name
    if p.exists():
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def _cache_write(name, data):
    CACHE_DIR.mkdir(exist_ok=True)
    tmp = CACHE_DIR / (name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    tmp.replace(CACHE_DIR / name)


def player_lamps(player_id, table, max_age_hours=6, log=print):
    """表の全譜面（md5, level, IRのランプ）。NO PLAY も含めて返る。"""
    name = f"table_{table}.json"
    cached = _cache_read(name)
    if cached and cached.get("player_id") == player_id and time.time() - cached["fetched_at"] < max_age_hours * 3600:
        return cached["charts"]
    try:
        d = _get("player_lamps.json", {"id": player_id, "table": table, "client_view": "all_clients"})
    except Exception as e:  # オフラインでも前回のキャッシュで動かす
        if cached:
            log(f"[warn] {table} の取得に失敗、キャッシュを使います: {e}")
            return cached["charts"]
        raise
    charts = [{"md5": c["md5"], "level": str(c["level"]), "ir_lamp": IR_LAMPS.get(c["lamp"], 0)} for c in d["charts"]]
    _cache_write(name, {"player_id": player_id, "fetched_at": time.time(), "charts": charts})
    log(f"[info] BMS-IR から {table} を取得: {len(charts)} 譜面")
    return charts


def chart_info(md5s, log=print):
    """ローカルに無い譜面の曲名・ノーツ数・BPM。結果は cache/charts.json に恒久保存。"""
    cache = _cache_read("charts.json") or {}
    need = [m for m in dict.fromkeys(md5s) if m not in cache]
    for i in range(0, len(need), 50):
        batch = need[i:i + 50]
        try:
            d = _get("chart.json", {"md5": ",".join(batch)})
        except Exception as e:
            log(f"[warn] chart.json の取得に失敗: {e}")
            break
        for c in d["charts"]:
            if c.get("found"):
                cache[c["md5"]] = {k: c.get(k) for k in ("title", "subtitle", "notes", "min_bpm", "max_bpm")}
            else:
                cache[c["md5"]] = None
    if need:
        _cache_write("charts.json", cache)
    return {m: cache.get(m) for m in md5s}
