import argparse
import sys
import threading
import webbrowser

from .config import load_config
from .navigator import Navigator
from .server import serve


def main():
    ap = argparse.ArgumentParser(prog="lamp-navi")
    ap.add_argument("--config", help="config.json のパス")
    ap.add_argument("--menu", action="store_true", help="練習メニューを表示して終了")
    ap.add_argument("--no-browser", action="store_true", help="ブラウザを自動で開かない")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = load_config(args.config)
    if not cfg["bmsir_player_id"]:
        sys.exit("config.json の bmsir_player_id を設定してください")
    nav = Navigator(cfg)
    nav.load()

    if args.menu:
        for p in nav.profiles:
            s = p.summary()
            lab = s["type_labels"]
            print(f"[{s['name']}] 境目 {s['frontier']}  苦手 {[lab.get(t, t) for t in s['weak']]}"
                  f"  得意 {[lab.get(t, t) for t in s['strong']]}")
        for m in nav.menu:
            print(f"  {m['category']:<6} {m['label']:<5} {m['name']}  ({m['notes']}notes / {m['bpm']})"
                  f"  {m['lamp']} → {m['target']}  {m['reason']}")
        return

    httpd = serve(nav, cfg["port"])
    url = f"http://127.0.0.1:{cfg['port']}/"
    threading.Thread(target=nav.watch_forever, daemon=True).start()
    print(f"[info] {url} で表示中（OBS用は {url}?compact=1）。終了は Ctrl+C")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
