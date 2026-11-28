# 0001: CSV にデータ行が1行も入らない

- 日付: 2026-11-28
- 状態: 解決 (v1)
- 環境: SwitchBot CO2 Meter (W4900010)、Mac Studio、macOS、uv、bleak

## 症状
v0 のスクリプトを起動しても、CSV はヘッダー行だけのまま増えない。v0 は条件に合うアドバタイズが無いと何も出力しない作りだったので、「スキャンが動いていない」のか「全部捨てている」のか区別できなかった。

## 前段の問題: bleak のインストール
システムの `pip3 install bleak` は、Xcode 同梱の古い pip で pyobjc-core のソースビルドに落ちて失敗した。システムの Python は触らず、**uv + PEP 723**（スクリプト冒頭に依存関係を書く）に切り替えた。

## 切り分け
フィルタなしで全部記録するデバッグ版 `switchbot_co2_debug.py` を作り、実機の前で約4分動かした。

- 全アドバタイズ 1,980 件 → スキャン自体は生きている
- `fd3d` の service data は **3バイト**（`350064`）。device type は想定どおり `0x35`
- manufacturer data（company ID `0x0969`）に **16バイト**。v0 で想定していたバイト位置で読むと 23.3 ℃ / 58 % / 684 ppm になり、本体表示（23.3 ℃ / 58 % / 675 ppm）と合った

## 原因
1. 測定値は service data ではなく **manufacturer data** に載っていた。v0 は service data が15バイト未満だと捨てていたため、全件破棄していた
2. 温度の符号ビットを逆に解釈していた（実際は **bit 7 = 1 が正**）。v0 のままだと −23.3 ℃ になっていた

## 付随して分かったこと: Bluetooth の許可 (TCC)
- 実行するターミナルアプリに Bluetooth の許可がないと、`scanner.start()` で**無言のまま止まる**
- 自分の Info.plist に `NSBluetoothAlwaysUsageDescription` を持たないアプリ（今回は AI エージェントのデスクトップアプリ）の子プロセスとして起動すると、TCC によって **SIGABRT** で即終了する。クラッシュレポートの termination namespace が `TCC` になる

## 対処 (v1)
- manufacturer data `0x0969` をデコードする。電池だけは service data の byte 2 から取る
- macOS では service data と manufacturer data が別々のコールバックで届くことがある。そのため、service data で `0x35` を確認したアドレスの manufacturer data だけを採用する
- 起動時と、記録が無い60秒ごとにも状態を表示し、無言で空回りしないようにした
- CSV の生データ列は `raw_mfr_data`（manufacturer data の hex）にした

## 確認
- 60秒ごとにデータ行が追記されることを確認
- 同時刻の本体表示との照合: 表示 686 ppm / 23 ℃ / 57 % に対し、CSV は 693 ppm / 23.2 ℃ / 57 % → 一致
- バイト配置は公式の BLE open API（`meter.md` の Meter Pro / Meter Pro CO2 節）とも一致した。詳細は [docs/protocol.md](../protocol.md)
