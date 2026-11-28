#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["bleak"]
# ///
"""SwitchBot CO2センサー 受信デバッグ用。フィルタなしで全部出す。

使い方:
    uv run switchbot_co2_debug.py [--duration 120] [--log ~/co2-debug.log] [--passive]

- 受信した全アドバタイズを数える（0 ならスキャン自体が死んでいる＝許可/無線側の問題）
- service_data に fd3d を含むもの、manufacturer_data に SwitchBot (0x0969) を含むもの、
  名前に SwitchBot/Meter/WoSensor 等を含むものは生バイト列を全件ログ
- 10秒ごと・終了時にサマリ
- fd3d / 0x0969 のデータは本体 v0 のレイアウトでデコード試行も併記
"""

import argparse
import asyncio
import os
import sys
from collections import Counter
from datetime import datetime

from bleak import BleakScanner

FD3D_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"
SWITCHBOT_COMPANY_ID = 0x0969  # Woan Technology
NAME_HINTS = ("switchbot", "meter", "wosensor", "wo", "co2")
SUMMARY_INTERVAL = 10


def try_decode(data: bytes):
    """本体 v0 と同じレイアウト (byte 2/8/9/10/13-14) でのデコード試行。"""
    if len(data) < 15:
        return f"len={len(data)} <15 のため v0 レイアウトでは decode 不可"
    temp = (data[9] & 0x7F) + (data[8] & 0x0F) / 10.0
    temp_alt = temp if (data[9] & 0x80) else -temp  # Meter 系の bit7=1 が正 という解釈
    co2 = int.from_bytes(data[13:15], "big")
    ok = "CO2範囲内" if 400 <= co2 <= 2000 else "CO2範囲外"
    return (f"batt={data[2] & 0x7F}% temp={temp:.1f}(符号別解 {temp_alt:.1f}) "
            f"hum={data[10] & 0x7F}% co2={co2}ppm [{ok}]")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--duration", type=int, default=120)
    p.add_argument("--log", default=os.path.expanduser("~/co2-debug.log"))
    p.add_argument("--passive", action="store_true", help="scanning_mode=passive で試す")
    args = p.parse_args()

    logf = open(args.log, "a", encoding="utf-8")

    def log(msg):
        line = f"{datetime.now().strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    total = 0
    fd3d_count = 0
    mfr_sb_count = 0
    by_type = Counter()
    by_addr = Counter()
    sb_addrs = Counter()
    seen_uuid_keys = Counter()

    def on_adv(device, adv):
        nonlocal total, fd3d_count, mfr_sb_count
        total += 1
        by_addr[device.address] += 1
        for k in (adv.service_data or {}):
            seen_uuid_keys[k] += 1

        name = adv.local_name or device.name or ""
        sd = adv.service_data or {}
        md = adv.manufacturer_data or {}
        fd3d = None
        for k, v in sd.items():
            if "fd3d" in k.lower():
                fd3d = v
        sb_mfr = md.get(SWITCHBOT_COMPANY_ID)
        name_hit = any(h in name.lower() for h in NAME_HINTS) if name else False

        if fd3d is None and sb_mfr is None and not name_hit:
            return
        sb_addrs[device.address] += 1
        parts = [f"addr={device.address} rssi={adv.rssi} name={name!r}",
                 f"service_uuids={adv.service_uuids}"]
        if fd3d is not None:
            fd3d_count += 1
            if len(fd3d) > 0:
                by_type[f"0x{fd3d[0] & 0x7F:02x}"] += 1
            parts.append(f"fd3d len={len(fd3d)} hex={fd3d.hex()} "
                         f"byte0&0x7F=0x{(fd3d[0] & 0x7F) if fd3d else 0:02x}")
            parts.append(f"  v0decode(fd3d): {try_decode(fd3d)}")
        for cid, v in md.items():
            parts.append(f"mfr[0x{cid:04x}] len={len(v)} hex={v.hex()}")
        if sb_mfr is not None:
            mfr_sb_count += 1
            parts.append(f"  v0decode(mfr 0x0969): {try_decode(sb_mfr)}")
        for k, v in sd.items():
            if "fd3d" not in k.lower():
                parts.append(f"sd[{k}] len={len(v)} hex={v.hex()}")
        log(" | ".join(parts))

    def summary(tag):
        log(f"=== {tag}: total_adv={total} fd3d={fd3d_count} mfr0x0969={mfr_sb_count} "
            f"addrs={len(by_addr)} by_type={dict(by_type)} "
            f"switchbot_addrs={dict(sb_addrs)}")
        log(f"    service_data keys seen: {dict(seen_uuid_keys.most_common(8))}")

    mode = "passive" if args.passive else "active"
    log(f"--- debug start duration={args.duration}s mode={mode} log={args.log}")
    kwargs = {"detection_callback": on_adv}
    if args.passive:
        kwargs["scanning_mode"] = "passive"
    else:
        kwargs["scanning_mode"] = "active"
    scanner = BleakScanner(**kwargs)
    log("scanner.start() 呼び出し中… ここで止まる場合は Bluetooth 許可待ち/拒否の可能性")
    await scanner.start()
    log("scanner.start() 完了。受信中")
    try:
        elapsed = 0
        while elapsed < args.duration:
            await asyncio.sleep(SUMMARY_INTERVAL)
            elapsed += SUMMARY_INTERVAL
            summary(f"{elapsed}s")
    except asyncio.CancelledError:
        pass
    finally:
        await scanner.stop()
        summary("FINAL")
        if total == 0:
            log("!!! アドバタイズが1件も来ていない: Bluetooth 許可（システム設定 > "
                "プライバシーとセキュリティ > Bluetooth で実行元のターミナル）を確認")
        logf.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
