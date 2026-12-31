# Compatibility – radios, TNCs and other devices

*Suomeksi: [COMPATIBILITY.fi.md](COMPATIBILITY.fi.md)*

This table lists the hardware Monitor for Amateur Radio is known to work with. The app is not tied to any particular
model: anything that speaks KISS, AGWPE or plain sound-card audio will most likely work even if it is not listed here.

**Status:**

- ✅ **tested** – the developer has used the combination with a real radio.
- 🧪 **experimental** – support is built from the device documentation and sample data but has not yet been tried on real hardware.
- 👥 **user-reported** – a user has reported that the combination works.

Did your device work – or did something go wrong? Tell us with the app's *Send feedback / logs* (App tab) or in GitHub
issues, and the table will grow. Please mention the radio model, cable or TNC, operating system and the radio type you chose.

## APRS radios and TNCs

| Device / combination | Radio type in the app | Receive | Transmit | OS | Status |
|---|---|---|---|---|---|
| Yaesu FTM-100 + HRI-200 | Sound card, packet 1200 (built-in Direwolf), PTT via radio control (rigctld) | ✔ | ✔ | Linux (Ubuntu) | ✅ |
| Yaesu FTM-310DE + SCU-20 (DATA jack) | Yaesu FTM (receive only) | ✔ | – | Linux (Ubuntu) | ✅ – guide: [FTM-310 + SCU-20 on Linux](GUIDE-FTM310-LINUX.md) |
| Yaesu FTM-100/300/400/500 + SCU-20 or SCU-56 | Yaesu FTM (receive only) | ✔ | – | all | 🧪 (same packet output as the FTM-310) |
| NeoAPRS (radio behind NeoAPRS) | KISS TCP | ✔ | ✔ | Linux, Windows, macOS | ✅ |
| Graywolf | KISS TCP | ✔ | ✔ | Windows | ✅ |
| Dire Wolf (separate) | KISS TCP or AGWPE | ✔ | ✔ | all | ✅ (the same Direwolf ships with the app) |
| Digirig Mobile | Sound card, packet 1200, PTT via the serial RTS line; CAT on the same port | ✔ | ✔ | all | 🧪 – guide: [Direwolf + Digirig](GUIDE-DIREWOLF-DIGIRIG.md) |
| Digirig Lite / CM108 sound card | Sound card, packet 1200, PTT via sound-card GPIO | ✔ | ✔ | all | 🧪 – guide: [Direwolf + Digirig](GUIDE-DIREWOLF-DIGIRIG.md) |
| RTL-SDR dongle (RTL2832U chip, tuner e.g. R820T2, R828D, E4000 or FC0013 – aircraft are heard less well with an FC0013; any brand) | App → SDR dongle: APRS, aircraft, their messages, ships (AIS) or listening (2 m, 70 cm, and HF with a dongle that has an HF input) | ✔ | – | all | ✅ ships and aircraft messages (dongle RTL2838UHIDIR), other uses 🧪 |
| Airspy R2, Airspy Mini | App → SDR dongle: APRS, aircraft, their messages, ships (AIS) or listening (2 m, 70 cm and HF; below 24 MHz with the SpyVerter converter) | ✔ | – | all | 🧪 |
| SignaLink USB | Sound card, packet 1200, VOX | ✔ | ✔ | all | 🧪 |
| LoRa APRS device: ESP32 board with CA2RXU's iGate firmware (KISS turned on in its TNC settings) | KISS TCP (port 8001) or KISS TNC on a serial port (115200), use LoRa APRS | ✔ | ✔ | all | 🧪 |
| Mobilinkd TNC (USB or Bluetooth) | KISS TNC on a serial port | ✔ | ✔ | all | 🧪 |
| Kenwood TH-D74 / TH-D75 (KISS mode) | KISS TNC on a serial port | ✔ | ✔ | all | 🧪 |
| Kenwood TM-D710 / TH-D72 | Kenwood TM-D710 / TH-D72 (KISS switched on automatically) | ✔ | ✔ | all | 🧪 |
| Kantronics KPC-3+ | Kantronics KPC-3+ | ✔ | ✔ | all | 🧪 |
| Kenwood TH-D7, TM-D700, TS-2000 | TNC-2 text mode | ✔ | optional | all | 🧪 |
| soundmodem (UZ7HO) | AGWPE | ✔ | ✔ | Windows | 🧪 |
| AIS receiver (radio's 9600 bps data output) | Sound card, AIS | ✔ | – | all | 🧪 |

## Other devices and services

| Device | Used for | Status |
|---|---|---|
| SharkRF openSPOT3 | Status, talkgroup, APRS and POCSAG messages, profile backup | ✅ |
| SharkRF openSPOT (1) | Status and talkgroup | ✅ |
| SharkRF openSPOT2 | Status and talkgroup | 🧪 |
| USB GPS (NMEA, e.g. a u-blox stick) | Own position | ✅ |
| gpsd | Own position | 🧪 |
| Hamlib / rigctld (HRI-200 CAT bridge) | Frequency, mode and PTT | ✅ |
| Hamlib / rigctld, other radios | Frequency and mode | 🧪 (depends on Hamlib's radio support) |
| Pat (Winlink, telnet) | Winlink tab and sessions in the log | ✅ |
| WSJT-X / JTDX / MSHV (UDP) | QSOs to the log | 🧪 |

## Operating systems

| System | Package | Status |
|---|---|---|
| Windows 10/11 (x64) | installer or portable zip | ✅ |
| macOS 11+ (Apple Silicon and Intel) | dmg (universal) | ✅ |
| Linux x86_64 (Ubuntu 22.04 or newer) | tar.gz | ✅ |
| Linux arm64 (Raspberry Pi 4/5, 64-bit Raspberry Pi OS) | tar.gz | 🧪 (new in 0.46) |
| iPad / phone in a browser | the app's local network access (nothing to install) | ✅ |
