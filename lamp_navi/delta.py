"""Delta System（BMS ライブラリ）の譜面傾向値を CSV から読む。

CSV は配布しない。各自が BMS ライブラリで生成して置く（README「Delta System の傾向値」）。
"""
import csv
from pathlib import Path

from .config import ROOT

METRICS = ("COMPLEX", "POWER", "RHYTHM", "SCRATCH", "HOLDING", "GIMMICK")
MD5_COL = "ハッシュ値(MD5)"
REQUIRED = (MD5_COL,) + METRICS
GUIDE = ("BMS ライブラリで、出力項目に「ハッシュ値(MD5)」と COMPLEX／POWER／RHYTHM／SCRATCH／HOLDING／GIMMICK を"
         "選んで CSV を出力し、{path} に置いてください（手順は README の「Delta System の傾向値」）。")


def _shown(path):
    """案内に出す場所。lamp-navi のフォルダの中なら、そこからの相対パスにする。"""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def load(path, log=print):
    """md5 -> {指標: 値} と、画面に出す状態を返す。CSV がなくても空で返し、案内を出す。"""
    path = Path(path)
    shown = _shown(path)
    status = {"loaded": False, "path": shown, "charts": 0, "message": ""}
    if not path.exists():
        status["message"] = "Delta System の傾向値はまだ使っていません。" + GUIDE.format(path=shown)
        log(f"[info] {status['message']}")
        return {}, status
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, [])
            idx = {name.strip(): i for i, name in enumerate(header)}
            missing = [c for c in REQUIRED if c not in idx]
            if missing:
                status["message"] = (f"{path.name} に {'・'.join(missing)} の列がありません。" +
                                     GUIDE.format(path=shown))
                log(f"[warn] {status['message']}")
                return {}, status
            out, skipped = {}, 0
            for row in reader:
                if len(row) != len(header):  # 引用符なしのカンマ入りの文字列で列がずれた行
                    skipped += 1
                    continue
                md5 = row[idx[MD5_COL]].strip().lower()
                try:
                    vals = {m: float(row[idx[m]]) for m in METRICS}
                except ValueError:
                    skipped += 1
                    continue
                if md5:
                    out[md5] = vals
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        status["message"] = f"{path.name} を読めませんでした（{e}）。" + GUIDE.format(path=shown)
        log(f"[warn] {status['message']}")
        return {}, status
    if skipped:
        log(f"[warn] {path.name}: 列の数が合わない行など {skipped} 行を飛ばしました。"
            "タイトルなど文字の列は出力項目から外してください。")
    status.update(loaded=bool(out), charts=len(out))
    if not out:
        status["message"] = f"{path.name} に読める行がありません。" + GUIDE.format(path=shown)
        log(f"[warn] {status['message']}")
    return out, status
