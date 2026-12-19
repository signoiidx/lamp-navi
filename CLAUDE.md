# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 概要

beatoraja のプレーに合わせて、発狂BMS／Satellite／Stella／Overjoy 難易度表から練習譜面を提案するローカルツール。Python 3.9+ の標準ライブラリだけで動く（依存パッケージなし、ビルド・lint の仕組みはない。テストは標準の `unittest`）。UI・ログ・コメント・コミットメッセージは日本語。

## コマンド

```sh
python -m lamp_navi                 # サーバー起動 + score.db 監視 + ブラウザを開く（Windows では start.bat も同じ）
python -m lamp_navi --menu          # 練習メニューをコンソールに出して終了（分析ロジックの動作確認に使う）
python -m lamp_navi --no-browser    # ブラウザを開かない
python -m lamp_navi --config path/to/config.json
python -m unittest                  # tests/ のテスト（beatoraja のデータも通信も使わない）
```

- `config.json`（gitignore 済み）が必要。`config.example.json` からコピーする。`bmsir_player_id` が 0 だと起動時に終了する。
- テストは `tests/helpers.py` の `chart()`／`ladder()` で作った譜面データと、一時ファイルの SQLite で動かす。分析ロジックや DB の読み方を変えたらテストも足す。
- 実行には実際の beatoraja の `songdata.db` / `player/<player>/score.db` と BMS-IR への通信が必要。
- `cache/`（gitignore 済み）に BMS-IR の応答を `table_refresh_hours`（既定 6 時間）保存する。分析を BMS-IR の最新データで確かめたいときは消す。

## アーキテクチャ

データの流れ：`bmsir.py`（表の譜面一覧と IR ランプ）→ `localdb.py`（曲情報と自己ベスト）→ `analysis.py`（分析と提案）→ `navigator.py`（状態の保持と監視）→ `server.py` + `static/index.html`（表示）。

- **譜面の識別キー**：BMS-IR の表は **md5**、`score.db` は **sha256** で譜面を表す。`songdata.db`（なければ BMS-IR の `chart.json`）で md5→sha256 を引いて結びつける。sha256 が引けない譜面は「未所持」（`Chart.owned == False`）として提案から外す。同じ譜面が複数の表にあるので `Navigator.by_sha` は sha256 → `[Chart]`。
- **Delta System の傾向値**（任意）：`delta.py` が各自で生成した CSV（`delta_csv`、既定 `data/list.csv`、gitignore 済み）を見出し名で読み、md5 で `Chart.delta` に付ける。`Profile._tag_delta` が同じ表・同じレベル内の上位 25% に `"SCRATCH高"` などのタグを付け、`Chart.tags` 経由でノーツ数・BPM の区分と同じ苦手／得意判定に入る。CSV は配布しない方針なので、ないときは `delta_status` の案内を画面とログに出して従来どおり動かす。画面では `Chart.to_dict()` の `tags` のうち、`delta_tags` と苦手／得意に当たる区分を譜面の印として出す（`Profile.weak`／`strong` に入っている印は赤／緑）。区分名（`"2500〜"`、`"SCRATCH高"`）は内部のキーのままで、画面とメニューの理由には `analysis.type_label()`（`TYPE_LABELS`、`summary()` の `type_labels`）で「ノーツ2500以上」「皿が多い」などの言葉にして出す。「実力の目安」は `Profile.summary()` の `type_stats`（区分ごとの割合・`judge`（weak／strong／slight_weak／slight_strong、slight は表示だけ）・`examples`）、`overall`（判定範囲全体の EASY 以上の割合）、`range`（判定範囲）で描く。compact 表示には出さない。
- **ランプ**は `Chart.lamp = max(ir_lamp, local_lamp)`。値は beatoraja の clear 値（0=NO PLAY … 4=EASY, 5=NORMAL, 6=HARD …、`LAMP_NAMES` 参照）。`load_scores` は mode 違いの行を一番良いランプにまとめ、`playcount`／`clearcount` は合計する（`since` を渡すと、更新のあった譜面だけを mode 違いの行も含めて読み直す）。
- **DB は読み取り専用**（`?mode=ro` の URI）で開き、beatoraja が書き込み中のときは `_retry` で再試行する。beatoraja のデータへ書き込む変更は入れないこと。
- **分析**（`analysis.Profile`、表ごとに 1 つ）：ゲージ別の「境目」（クリア率 6 割未満の最初のレベル、プレー済み 5 譜面以上）と、ノーツ数・BPM の区分による苦手／得意判定。`candidates()` が枠ごとの候補を作り（NO PLAY の譜面は初見と地力／苦手克服／挑戦の両方の候補になる）、`build_menu()` が `menu_size` 曲 + 初見枠 `noplay_slots` 曲に絞る。初見以外の枠は `_adjust()` で、同じレベル・同じランプの中で BP 率（`Chart.bp_rate`、`Profile.bp_rank`）が少ない譜面を先に、`Chart.fails`（`playcount - clearcount`）が `STUCK_FAILS` 以上の未クリア譜面を後にする。`bp_rank` は読み込み時の `local_lamp` で作るので、ランプがその後変わった譜面には使わない（`bp_pct()` が None）。各枠の選び方の仕様は README の「しくみ」にあり、ロジックを変えたら README も合わせて直す。
- **監視**（`Navigator.watch_forever`、デーモンスレッド）：`score.db` の mtime が変わったら `date > last_date` の行だけ読み、`_on_play` → `_feedback` でイベント（結果・一言コメント・次の 1 曲）を作る。同じ譜面で更新なしが `SWITCH_AFTER`（1）回でメニューの次の譜面（メニュー外なら `suggest_next`）に切り替え、`DROP_AFTER`（2）回続くと `suggest_next(stuck=True)` で同じタイプの 1 つ下のレベルをすすめる。ランプは全表の譜面に反映し、イベントと次の 1 曲は `Navigator.active` の表の譜面だけで作る。状態は `Navigator.lock`（RLock）で守る。HTTP サーバーは別スレッドなので、状態に触るときは必ずロックを取る。
- **ランプ更新の記録**（`history.LampHistory`）：`scorelog.db`（読み取り専用、なくてもよい）の行から、譜面ごとのそれまでの最高ランプを超えたときだけを更新として持つ。`Navigator._poll_log` が `scorelog.db` の mtime を `score.db` とは別に見て差分を足す。`summary()` は表にある譜面だけを数え、1 日は `DAY_START_HOUR`（5 時）で区切る。`/api/state` の `history` で画面に出す（compact 表示には出さない）。
- **HTTP**：`GET /api/state`（フロントが 3 秒おきに取得）、`POST /api/rebuild`（達成済みを除いてメニュー再生成。`Navigator.shown` に入っている、前に出した譜面は `build_menu(avoid=...)` で各枠の後ろに回して別の譜面を選ぶ）、`POST /api/reload`（全データ再読み込み）、`POST /api/tables`（`{"tables": [...]}` で提案に使う表を絞り込み、メニュー再生成。`Navigator.active` に保持し、推定は全表で続ける）。`127.0.0.1` のみで待ち受ける。
- **フロント**は単一の `static/index.html`（素の JS）。`?compact=1` で OBS 用の小さな透過表示になる（`.full` クラスの要素を隠す）。
- 表の種類と表示ラベルは `config.TABLE_LABELS`、画面に出す表の名前は `config.TABLE_NAMES`（表を増やすときは両方と README の表にそろえる）、設定の既定値は `config.DEFAULTS`。設定項目を増やすときは `DEFAULTS`・`config.example.json`・README をそろえる。
