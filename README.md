# switchbot-co2-logger

**English** | [日本語](README.ja.md)

Log a **SwitchBot CO2 Meter** to a CSV file on your Mac by passively listening to its Bluetooth LE advertisements.
No hub, no cloud API, no pairing, no SwitchBot app. The data stays on your machine.

```
timestamp,address,co2_ppm,temperature_c,humidity_pct,battery_pct,rssi,raw_mfr_data
2026-11-28T19:35:52+09:00,1A2B3C4D-…,734,23.8,55,100,-50,…
```

The CSV is plain enough for a spreadsheet, a script, or a personal AI agent to read later.
The project was built so that an agent could look back over a day of room air quality,
while the Mac itself stays responsible for anything that needs to happen *now*.

> Unofficial. Not affiliated with or endorsed by SwitchBot / Wonderlabs, Inc.

## Status

- Tested with a SwitchBot CO2 Meter (model W4900010) on a Mac Studio with Apple silicon and macOS 27, Python 3.11, and bleak 3.1.0
- macOS only. The logger uses CoreBluetooth through [bleak](https://github.com/hbldh/bleak). bleak runs on other OSes too, but the launch-at-login setup and the notes here are for macOS
- Small and experimental. Log messages are currently in Japanese

## How it works

The meter broadcasts an advertisement every few seconds. The readings are in the **manufacturer data**
(company ID `0x0969`), and the service data (`fd3d`) carries only the device type (`0x35`) and battery level.
The logger keeps the latest reading per device and appends one row to the CSV every 60 seconds.
Byte layout and pitfalls: [docs/protocol.md](docs/protocol.md).

The meter only publishes a new measurement roughly every 10 minutes, so you will see repeated values in consecutive rows.

## Requirements

- macOS with Bluetooth
- [uv](https://docs.astral.sh/uv/) (`brew install uv`). The script declares its dependencies inline (PEP 723),
  so `uv run` creates an isolated environment with bleak. You don't need to `pip install` anything,
  and your system Python stays untouched

## Quick start

```
git clone https://github.com/reinforce-lab/switchbot-co2-logger.git
cd switchbot-co2-logger
uv run switchbot_co2_log.py --out ~/co2-log.csv
```

The first time, macOS asks whether your terminal app may use Bluetooth. Allow it.
A row is written every 60 seconds. Press Ctrl+C to stop.

Options:

| Option | Default | Meaning |
| --- | --- | --- |
| `--out PATH` | `~/co2-log.csv` | CSV to append to. The header is written only when the file is new |
| `--mac ID` | auto | Only accept this device. On macOS this is the CoreBluetooth UUID shown in the `address` column, not the MAC address |

## CSV columns

| Column | Meaning |
| --- | --- |
| `timestamp` | Local time with UTC offset (ISO 8601), when the row was written |
| `address` | Device identifier. On macOS a per-Mac CoreBluetooth UUID |
| `co2_ppm` | CO2 in ppm |
| `temperature_c` | Temperature in °C (one decimal) |
| `humidity_pct` | Relative humidity in % |
| `battery_pct` | Battery in %. Empty until the device's service data has been seen |
| `rssi` | Signal strength in dBm. Empty when CoreBluetooth reported "not available" (127) |
| `raw_mfr_data` | The manufacturer data as hex, for re-decoding later |

No row is written for a 60-second window in which nothing was received.

## Run at login (LaunchAgent)

```
scripts/install-launchagent.sh
```

This generates `~/Library/LaunchAgents/com.reinforcelab.switchbot-co2.plist` from
[launchd/](launchd/com.reinforcelab.switchbot-co2.plist.template) and starts it.
Set `CO2_LOG_OUT=/path/to.csv` to change the output, and `UV=/path/to/uv` to choose which uv binary runs it.
The agent runs only while you are logged in. That fits the idea of recording the room while you are using the Mac.

macOS will:

1. **Ask whether "uv" may use Bluetooth.** Under launchd the permission belongs to the uv binary, not to your terminal.
   Until you allow it, the log stops at the "スキャン開始中…" line and nothing is recorded.
2. **Add "uv" under System Settings › General › Login Items & Extensions › Allow in the Background**, switched on.
   You only get a notification, not a confirmation dialog. If you turn it off, the agent no longer starts at login.

Managing it:

```
# status
launchctl print gui/$(id -u)/com.reinforcelab.switchbot-co2 | grep -E "state =|pid =|runs =|last exit"
tail -3 ~/Library/Logs/switchbot-co2.log

# stop until next login (killing the process alone counts as a crash and it is restarted)
launchctl bootout gui/$(id -u)/com.reinforcelab.switchbot-co2

# start again
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.reinforcelab.switchbot-co2.plist

# restart after editing the script
launchctl kickstart -k gui/$(id -u)/com.reinforcelab.switchbot-co2

# remove completely (the CSV is kept)
scripts/uninstall-launchagent.sh
```

Logs: `~/Library/Logs/switchbot-co2.log` gets about one line per minute, about 80 KB a day; delete it whenever you like.
Errors go to `~/Library/Logs/switchbot-co2-error.log`.

Don't run the script by hand while the agent is running, or both will append to the same CSV.

## Behaviour to know about

- **Sleep.** Nothing is recorded while the Mac sleeps. After a wake, CoreBluetooth sometimes stops delivering
  advertisements even though the process is alive. The logger notices two silent minutes in a row, recreates the
  scanner, and exits for launchd to restart it if that does not help. Recording normally resumes within about
  2 minutes of waking. A display that is merely off does not interrupt recording.
- **Upgrading uv.** Because the Bluetooth permission is attached to the uv binary, `brew upgrade uv` may make macOS
  ask again. Until you answer, nothing is recorded. After upgrading, check that the log shows "受信開始".
- **Scope of the permission.** The permission belongs to uv as a whole, so other scripts that you run through uv can use Bluetooth too.
  Wrapping the logger in a small .app bundle with its own identity would fix this and the upgrade issue. That is not done yet.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Stuck at "スキャン開始中…" | Bluetooth permission is missing or pending for the launching app (your terminal, or uv under launchd). Check System Settings › Privacy & Security › Bluetooth |
| Process dies immediately with SIGABRT | It was launched from an app that does not declare `NSBluetoothAlwaysUsageDescription`, for example some editors or agent apps. Run it from Terminal or through the LaunchAgent |
| Running but no rows | Run `uv run switchbot_co2_debug.py`. It logs every advertisement and SwitchBot packet to `~/co2-debug.log` with a summary every 10 s. If the total count is 0, scanning itself is not working |
| `launchctl bootstrap` fails with `5: Input/output error` | The plist has a `com.apple.quarantine` attribute. The install script removes it. Manually: `xattr -d com.apple.quarantine <plist>` |
| `rssi` is empty in some rows | CoreBluetooth had no RSSI for those packets (it reports 127). The readings in the row are still valid |

## Development notes

How the format was worked out, what broke, and how it was fixed are recorded issue by issue in
[docs/devlog/](docs/devlog/README.md), in Japanese.
It also includes a design (not yet implemented) for a local notification when CO2 stays high.

## License

[MIT](LICENSE)
