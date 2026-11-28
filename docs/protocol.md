# SwitchBot CO2 Meter — BLE advertisement format

Verified on a real **SwitchBot CO2 Meter (W4900010)** on macOS (CoreBluetooth via bleak 3.1.0),
by comparing decoded values with the device's own display.
It matches the "Meter Pro / Meter Pro CO2" section of the SwitchBot BLE open API
([OpenWonderLabs/SwitchBotAPI-BLE `devicetypes/meter.md`](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/meter.md)).
Note that the section itself says it is based on [pySwitchbot](https://github.com/sblibs/pySwitchbot), not on a firmware specification.

The readings are **not** in the service data. They are in the **manufacturer data**.

## Service data — UUID `0000fd3d-0000-1000-8000-00805f9b34fb` (3 bytes)

| Byte | Meaning |
| --- | --- |
| 0 | bit 6–0: device type. **`0x35`** for the CO2 Meter |
| 1 | status flags |
| 2 | bit 6–0: battery, % |

Example: `35 00 64` → type 0x35, battery 100 %.

## Manufacturer data — company ID `0x0969` (16 bytes, after the 2-byte company ID)

| Byte | Meaning |
| --- | --- |
| 0–5 | device MAC address |
| 6 | sequence counter (changes when a new measurement is published) |
| 7 | (unused here) |
| 8 | bit 3–0: temperature, tenths of °C |
| 9 | bit 7: sign (**1 = positive**, 0 = negative); bit 6–0: temperature, whole °C |
| 10 | bit 7: display unit (0 = °C, 1 = °F); bit 6–0: humidity, % |
| 11–12 | (unused here) |
| 13–14 | CO2, ppm, big-endian unsigned 16-bit |
| 15 | (unused here) |

Example: `xx xx xx xx xx xx 33 e4 03 97 3a 00 06 02 ac 00`

- temperature = 0x97 & 0x7F = 23, + (0x03 & 0x0F) / 10 → **+23.3 °C** (bit 7 set → positive)
- humidity = 0x3a & 0x7F = **58 %**
- CO2 = 0x02ac = **684 ppm**

## Things that are easy to get wrong

- **Service data is only 3 bytes.** Code that expects the readings in the service data
  (as older SwitchBot meters did) sees nothing and silently drops every packet.
- **The temperature sign is inverted compared with what you might guess:** bit 7 set means positive.
- **On macOS the two parts can arrive in separate callbacks.** A callback may carry only the
  manufacturer data, or only the service data. The logger remembers which addresses
  sent service data with type `0x35`, and accepts manufacturer data only from those addresses.
- **macOS hides the real MAC address.** `device.address` is a CoreBluetooth UUID that is
  stable per Mac. The real MAC is in manufacturer data bytes 0–5.
- **New measurements are infrequent.** In our observation the values change roughly every
  10 minutes, while advertisements repeat every few seconds. Consecutive identical rows in the CSV are expected.
- **RSSI 127 means "not available".** CoreBluetooth reports 127 when it has no RSSI for a
  packet; it is a reserved value, not a reading.
