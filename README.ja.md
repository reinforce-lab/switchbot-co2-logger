# switchbot-co2-logger

[English](README.md) | **日本語**

**SwitchBot CO2センサー**の値を、Bluetooth LE のアドバタイズを受信するだけで、Mac 上の CSV に記録します。
ハブ、クラウド API、ペアリング、SwitchBot アプリはどれも使いません。データは手元の Mac から外に出ません。

```
timestamp,address,co2_ppm,temperature_c,humidity_pct,battery_pct,rssi,raw_mfr_data
2026-11-28T19:35:52+09:00,1A2B3C4D-…,734,23.8,55,100,-50,…
```

CSV は単純な形式なので、表計算ソフトやスクリプト、個人用の AI エージェントがあとから読めます。
もともとは、AI エージェントが1日の部屋の空気を振り返れるようにするために作りました。「今すぐ」必要な対応は Mac 側が受け持つ、という分担です。

> 非公式のツールです。SwitchBot / Wonderlabs, Inc. とは関係がありません。

## 状況

- 動作確認：SwitchBot CO2センサー（W4900010）、Mac Studio（Apple シリコン、macOS 27）、Python 3.11、bleak 3.1.0
- macOS 専用です。[bleak](https://github.com/hbldh/bleak) 経由で CoreBluetooth を使います。bleak 自体は他の OS でも動きますが、ログイン時の自動起動と、この文書の注意点は macOS 向けです
- 小さな実験的プロジェクトです。ログのメッセージは今のところ日本語です

## しくみ

センサーは数秒おきにアドバタイズを送っています。測定値は **manufacturer data**（company ID `0x0969`）に入っています。service data（`fd3d`）には、device type（`0x35`）と電池残量しかありません。
ロガーは機器ごとに最新の値を保持し、60秒に1回 CSV に1行追記します。バイト配置と、間違えやすい点は [docs/protocol.md](docs/protocol.md)（英語）にまとめてあります。

センサーが新しい測定値を出すのは約10分に1回なので、CSV では同じ値の行が続きます。

## 必要なもの

- Bluetooth が使える macOS
- [uv](https://docs.astral.sh/uv/)（`brew install uv`）。スクリプトの冒頭に依存関係を書いてある（PEP 723）ので、`uv run` が bleak 入りの専用環境を自動で作ります。`pip install` は不要で、システムの Python には触りません

## すぐに試す

```
git clone https://github.com/reinforce-lab/switchbot-co2-logger.git
cd switchbot-co2-logger
uv run switchbot_co2_log.py --out ~/co2-log.csv
```

初回は、ターミナルアプリに Bluetooth の使用を許可するか聞かれるので、許可してください。
60秒ごとに1行記録されます。Ctrl+C で終了します。

| オプション | 既定値 | 意味 |
| --- | --- | --- |
| `--out PATH` | `~/co2-log.csv` | 追記先の CSV。ファイルが新しいときだけヘッダーを書きます |
| `--mac ID` | 自動 | この機器だけを受け付けます。macOS では MAC アドレスではなく、`address` 列に出る CoreBluetooth の UUID を指定します |

## CSV の列

| 列 | 意味 |
| --- | --- |
| `timestamp` | 書き込んだ時刻（ローカル時刻、UTC オフセット付き ISO 8601） |
| `address` | 機器の識別子。macOS では Mac ごとに決まる CoreBluetooth の UUID |
| `co2_ppm` | CO2（ppm） |
| `temperature_c` | 温度（℃、小数1桁） |
| `humidity_pct` | 湿度（%） |
| `battery_pct` | 電池（%）。機器の service data をまだ受信していないときは空欄 |
| `rssi` | 電波強度（dBm）。CoreBluetooth が「取得不可」（127）を返したときは空欄 |
| `raw_mfr_data` | manufacturer data の hex。あとでデコードし直すため |

60秒の間に何も受信しなかったときは、行を書きません。

## ログイン時に自動で動かす（LaunchAgent）

```
scripts/install-launchagent.sh
```

[launchd/](launchd/com.reinforcelab.switchbot-co2.plist.template) のテンプレートから `~/Library/LaunchAgents/com.reinforcelab.switchbot-co2.plist` を作って起動します。
出力先は `CO2_LOG_OUT=/path/to.csv` で、使う uv は `UV=/path/to/uv` で変えられます。
動くのはログインしている間だけです。「Mac を使っている間の部屋を記録する」という考え方に合わせています。

macOS では次のことが起きます。

1. **「uv」が Bluetooth を使ってよいか聞かれます。** launchd から起動したときは、許可はターミナルではなく uv のバイナリに付きます。許可するまでは、ログが「スキャン開始中…」で止まり、何も記録されません。
2. **システム設定 › 一般 › ログイン項目と機能拡張 の「バックグラウンドでの実行を許可」に「uv」がオンの状態で追加されます。** 出るのは通知だけで、確認ダイアログは出ません。オフにすると、次のログインから起動しなくなります。

操作：

```
# 状態確認
launchctl print gui/$(id -u)/com.reinforcelab.switchbot-co2 | grep -E "state =|pid =|runs =|last exit"
tail -3 ~/Library/Logs/switchbot-co2.log

# 次のログインまで止める（プロセスを kill するだけだと異常終了扱いで再起動される）
launchctl bootout gui/$(id -u)/com.reinforcelab.switchbot-co2

# 再開
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.reinforcelab.switchbot-co2.plist

# スクリプトを直したあとの再起動
launchctl kickstart -k gui/$(id -u)/com.reinforcelab.switchbot-co2

# 完全に外す（CSV は残る）
scripts/uninstall-launchagent.sh
```

ログ：`~/Library/Logs/switchbot-co2.log` には1分に1行、1日で約80KB書かれます。いつ消しても構いません。エラーは `~/Library/Logs/switchbot-co2-error.log` に出ます。

常駐が動いている間は、手動でスクリプトを実行しないでください。同じ CSV に二重に書き込まれます。

## 知っておいてほしい挙動

- **スリープ**：スリープ中は記録されません。復帰後、プロセスは生きていても CoreBluetooth がアドバタイズを届けなくなることがあります。ロガーは受信ゼロが2分続いたことに気づくとスキャナを作り直し、それでもだめなら終了して launchd に再起動させます。通常は復帰から約2分で記録が戻ります。画面が消えているだけなら記録は続きます。
- **uv の更新**：Bluetooth の許可は uv のバイナリに付いているため、`brew upgrade uv` のあとでまた許可を聞かれることがあります。答えるまでは記録されないので、更新後はログに「受信開始」が出ているか確認してください。
- **許可の範囲**：許可は uv 全体に付くので、uv 経由で動かす他のスクリプトも Bluetooth を使えます。ロガーを独自の識別子を持つ小さな .app バンドルに包めば、この問題と uv の更新の問題を解消できます（未実施）。

## 困ったとき

| 症状 | 原因と対処 |
| --- | --- |
| 「スキャン開始中…」で止まる | 起動元（ターミナル、または launchd 経由なら uv）に Bluetooth の許可がない、または許可待ち。システム設定 › プライバシーとセキュリティ › Bluetooth を確認 |
| 起動直後に SIGABRT で落ちる | `NSBluetoothAlwaysUsageDescription` を宣言していないアプリ（一部のエディタや AI エージェントのアプリなど）から起動している。ターミナルか LaunchAgent から動かす |
| 動いているのに行が増えない | `uv run switchbot_co2_debug.py` を実行する。全アドバタイズと SwitchBot のパケットを `~/co2-debug.log` に記録し、10秒ごとに集計を出す。全件数が0ならスキャン自体が動いていない |
| `launchctl bootstrap` が `5: Input/output error` で失敗する | plist に `com.apple.quarantine` 属性が付いている。インストール用スクリプトは自動で外す。手動なら `xattr -d com.apple.quarantine <plist>` |
| 一部の行で `rssi` が空欄 | そのパケットでは CoreBluetooth が RSSI を取れなかった（127 を返した）。その行の測定値は正しい |

## 開発の記録

フォーマットをどう突き止めたか、何が壊れてどう直したかを、1件ずつ [docs/devlog/](docs/devlog/README.md) に残しています。
CO2 が高い状態が続いたときに Mac で通知する仕組みの設計（未実装）もここにあります。

## ライセンス

[MIT](LICENSE)
