import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
CACHE_DIR = ROOT / "cache"

DEFAULTS = {
    "beatoraja_dir": "C:/beatoraja",
    "player": "player1",
    "bmsir_player_id": 0,
    "tables": ["official", "satellite", "stella", "overjoy"],
    "port": 8765,
    "poll_seconds": 3,
    "menu_size": 8,
    "noplay_slots": 2,
    "table_refresh_hours": 6,
    "delta_csv": "data/list.csv",
}

TABLE_LABELS = {
    "official": "★",
    "satellite": "sl",
    "stella": "st",
    "genocide_normal": "☆",
    "overjoy": "★★",
}

# 画面に出す表の名前（キーは BMS-IR の表の ID）
TABLE_NAMES = {
    "official": "発狂BMS",
    "satellite": "Satellite",
    "stella": "Stella",
    "genocide_normal": "通常難易度",
    "overjoy": "Overjoy",
}


def load_config(path=None):
    path = Path(path) if path else CONFIG_PATH
    cfg = dict(DEFAULTS)
    if path.exists():
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    base = Path(cfg["beatoraja_dir"])
    cfg["songdata_db"] = str(base / "songdata.db")
    cfg["score_db"] = str(base / "player" / cfg["player"] / "score.db")
    cfg["scorelog_db"] = str(base / "player" / cfg["player"] / "scorelog.db")
    delta = Path(cfg["delta_csv"])
    cfg["delta_csv"] = str(delta if delta.is_absolute() else ROOT / delta)
    return cfg
