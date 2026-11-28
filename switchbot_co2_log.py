#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["bleak"]
# ///
"""SwitchBot CO2センサー (W4900010) の BLE アドバタイズを受信し、CSVに記録する。

v1 (2026-11-28, 実機ログで確定したレイアウトに修正):
- ペアリングも接続もしない。アドバタイズをパッシブに受けるだけ
- 測定値は service_data(fd3d) ではなく manufacturer_data (company id 0x0969, 16バイト) に載る
    mfr[0:6]   : 本体の MAC アドレス
    mfr[8]     : 温度の小数部（下位4ビット / 10）
    mfr[9]     : bit7=符号（1=正, 0=負）、下位7ビット=温度の整数部
    mfr[10]    : 湿度 %（下位7ビット）
    mfr[13:15] : CO2 ppm（big-endian uint16）
- service_data(fd3d) は 3 バイトだけ: [0]=device type 0x35, [2]=電池 %（下位7ビット）
- macOS では fd3d と 0x0969 が別々のアドバタイズで届くことがあるため、
  fd3d で device type 0x35 を確認したアドレスの 0x0969 データを採用する
- 60秒に1回、その時点の最新値を1行書く。受信がない間も60秒ごとに状態を表示する
- v1.1: スリープ復帰後にスキャンが無言で止まる対策。全アドバタイズ 0 件が2区間続いたら
  スキャンを張り直し、それでも 0 件なら exit(1) して launchd の再起動に任せる
- v1.2: RSSI 127 (CoreBluetooth の「取得不可」の番兵値) を書かない。同じ区間の
  有効な RSSI を使い、なければ rssi 列を空欄にする (列構成は不変)

使い方 (Mac, uv を使う。システムの python3/pip は使わない):
    uv run switchbot_co2_log.py [--out ~/co2-log.csv] [--mac <macOSのデバイスUUID>]
Bluetooth の許可は「実行するターミナルアプリ」に対して必要
（システム設定 > プライバシーとセキュリティ > Bluetooth）。
"""

import argparse
import asyncio
import csv
import os
import sys
from datetime import datetime

from bleak import BleakScanner

SWITCHBOT_SERVICE_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"
SWITCHBOT_COMPANY_ID = 0x0969
DEVICE_TYPES_METER_PRO_CO2 = {0x35}
LOG_INTERVAL_SEC = 60
# CoreBluetooth は RSSI が取れなかった時に 127 を返す (Apple の
# didDiscoverPeripheral のドキュメントで予約値。bleak は値をそのまま渡す)
RSSI_UNAVAILABLE = 127
ZERO_ADV_LIMIT = 2  # 全アドバタイズ 0 件の区間がこの回数続いたらスキャンを張り直す


def decode_mfr(mfr: bytes):
    """manufacturer_data[0x0969] (16バイト) をデコードする。"""
    if len(mfr) < 15:
        return None
    temp = (mfr[9] & 0x7F) + (mfr[8] & 0x0F) / 10.0
    if not (mfr[9] & 0x80):
        temp = -temp
    return {
        "temperature_c": round(temp, 1),
        "humidity_pct": mfr[10] & 0x7F,
        "co2_ppm": int.from_bytes(mfr[13:15], "big"),
        "device_mac": mfr[0:6].hex(":").upper(),
    }


def log(msg):
    print(f"{datetime.now().strftime('%H:%M:%S')} {msg}", flush=True)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.expanduser("~/co2-log.csv"))
    parser.add_argument("--mac", default=None,
                        help="対象のアドレス（macOS では bleak が返す UUID）。省略時は自動検出")
    args = parser.parse_args()

    co2_addrs = set()   # fd3d で device type 0x35 を確認したアドレス
    battery = {}        # address -> 電池 %
    latest = {}         # address -> (decoded, raw_mfr_hex, rssi)
    adv_count = 0

    def on_adv(device, adv):
        nonlocal adv_count
        adv_count += 1
        addr = device.address
        if args.mac and addr.upper() != args.mac.upper():
            return
        sd = (adv.service_data or {}).get(SWITCHBOT_SERVICE_UUID)
        if sd and (sd[0] & 0x7F) in DEVICE_TYPES_METER_PRO_CO2:
            co2_addrs.add(addr)
            if len(sd) >= 3:
                battery[addr] = sd[2] & 0x7F
        mfr = (adv.manufacturer_data or {}).get(SWITCHBOT_COMPANY_ID)
        if not mfr or (addr not in co2_addrs and not args.mac):
            return
        decoded = decode_mfr(mfr)
        if decoded is not None:
            rssi = adv.rssi
            if rssi == RSSI_UNAVAILABLE:
                # 同じ区間に有効な RSSI があればそれを残す。なければ空欄
                prev = latest.get(addr)
                rssi = prev[2] if prev else ""
            latest[addr] = (decoded, mfr.hex(), rssi)

    out_exists = os.path.exists(args.out)
    with open(args.out, "a", newline="") as f:
        writer = csv.writer(f)
        if not out_exists:
            writer.writerow(["timestamp", "address", "co2_ppm", "temperature_c",
                             "humidity_pct", "battery_pct", "rssi", "raw_mfr_data"])
            f.flush()

        scanner = BleakScanner(detection_callback=on_adv, scanning_mode="active")
        log("スキャン開始中…（ここで止まる場合は Bluetooth 許可を確認）")
        await scanner.start()
        log(f"受信開始。{LOG_INTERVAL_SEC}秒ごとに {args.out} へ記録します (Ctrl+C で終了)")
        zero_streak = 0     # 全アドバタイズ 0 件の区間が続いた回数
        restarted = False   # 直近でスキャンを張り直したか
        try:
            while True:
                await asyncio.sleep(LOG_INTERVAL_SEC)
                now = datetime.now().astimezone().isoformat(timespec="seconds")
                if not latest:
                    log(f"記録なし（この{LOG_INTERVAL_SEC}秒の全アドバタイズ {adv_count} 件、"
                        f"CO2センサー検出 {len(co2_addrs)} 台）")
                # スリープ復帰後、プロセスは生きたままスキャンだけ止まることがある
                # (2026-11-28 実機で確認)。全アドバタイズ 0 件が続いたら張り直し、
                # それでもダメなら異常終了して launchd に再起動させる
                zero_streak = zero_streak + 1 if adv_count == 0 else 0
                if adv_count > 0:
                    restarted = False
                if zero_streak >= ZERO_ADV_LIMIT:
                    if restarted:
                        log("スキャンを張り直しても受信 0 件のまま。終了して launchd の再起動に任せる")
                        sys.exit(1)
                    log(f"全アドバタイズ 0 件が {zero_streak} 区間続いたため、スキャンを張り直す")
                    try:
                        await scanner.stop()
                    except Exception as e:
                        log(f"scanner.stop() 失敗: {e!r}")
                    scanner = BleakScanner(detection_callback=on_adv, scanning_mode="active")
                    await scanner.start()
                    log("スキャン再開")
                    zero_streak = 0
                    restarted = True
                for address, (d, raw, rssi) in list(latest.items()):
                    writer.writerow([now, address, d["co2_ppm"], d["temperature_c"],
                                     d["humidity_pct"], battery.get(address, ""), rssi, raw])
                    log(f"記録: CO2 {d['co2_ppm']} ppm / {d['temperature_c']}℃ / "
                        f"{d['humidity_pct']}% / 電池 {battery.get(address, '?')}%")
                f.flush()
                latest.clear()
                adv_count = 0
        except asyncio.CancelledError:
            pass
        finally:
            await scanner.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
