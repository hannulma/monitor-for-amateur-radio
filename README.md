# Monitor for Amateur Radio

[![Release](https://img.shields.io/github/v/release/hannulma/monitor-for-amateur-radio?include_prereleases&label=release)](https://github.com/hannulma/monitor-for-amateur-radio/releases)
[![CI](https://github.com/hannulma/monitor-for-amateur-radio/actions/workflows/ci.yml/badge.svg)](https://github.com/hannulma/monitor-for-amateur-radio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A desktop companion for the radio amateur** – one app for the [BrandMeister](https://brandmeister.network) DMR network,
**APRS** through your own radios and TNCs (messaging, a map of what your station hears, RF coverage and digipeaters),
a **contact log** with QRZ Logbook, eQSL and HamQTH upload, **check-in nets** with a shared Google Sheet, **satellite passes**, and
open-data **alerts** (weather, space weather, aurora, lightning, radiation, road traffic) delivered to your radio
(a DMR radio or an FM radio with APRS messaging) as text messages. Windows, macOS and Linux; everything runs on your own computer.

The program started as a BrandMeister talkgroup monitor (*Monitor for BrandMeister*); the release files and
internal names still use that name so that updates and saved settings keep working.

🌐 **Website: [hannulma.github.io/monitor-for-amateur-radio](https://hannulma.github.io/monitor-for-amateur-radio/)** – overview, screenshots and downloads.

🇫🇮 **[Suomenkielinen ohje → README.fi.md](README.fi.md)**

> [!NOTE]
> **Stable release 0.58.0.** New features arrive first in test versions (beta), which you can enable in
> *App → Version and updates*. Bug reports and feedback are very welcome in
> [Issues](https://github.com/hannulma/monitor-for-amateur-radio/issues).
> The user interface is available in **English**, **Finnish**, **German**, **Spanish**, **French**, **Italian**, **Swedish**, **Norwegian (Bokmål)**, **Danish** and **Icelandic** (App → Language and units). Feature settings are in the *Settings* section at the bottom of each tab.

![Monitor view](docs/screenshot-monitor.png)

## Features

Every map (APRS map, Propagation, satellites, repeater map) can be shown full screen with its ⛶ button; Esc or the
same button returns. Choices in the map and log drop-downs (e.g. period, packets, time window, mode) are remembered in
this browser.

The tabs are grouped: **BrandMeister · Statistics · Check-in │ APRS · Feeds · Winlink │ HF · Logs │ Services · Satellites · Monitoring · Propagation · Activations · Tools │ App**. Tabs you don't use can be hidden (*App → Appearance*); their functions keep running in the background.

### BrandMeister DMR

- **Talkgroup monitor** – watch talkgroups by number or wildcard (`244*`, `2441?`): who is talking right now,
  last activity, duration, via which repeater/hotspot, number of calls and total airtime. An antenna icon after the
  BrandMeister tab name shows when a monitored talkgroup is on the air.
- **Recent calls** – the last 10, 25, 50 or 100 calls, filterable by talkgroup; transmissions in progress are shown at
  the top with an ON AIR badge and a running duration.
- **Live audio** – listen to one or several talkgroups directly in the app (Hoseline audio stream), with the
  current talker, talker alias and level meter.
- **Nets today and tomorrow** – the FinDMR round ([6kw.fi](https://6kw.fi/findmr/)), W0WC's BrandMeister net
  calendar, your own ICS calendars and a list of your own; shown in your local time, marked when the net's talkgroup
  has traffic, with listen / check-in buttons and a reminder for nets in monitored talkgroups.
- **Friend alerts** (*BrandMeister → Settings → Friends list*) – desktop notification, sound and/or a text message to your radio when a station on your
  list keys up anywhere on the network.
- **Station card** – click any callsign for registry data, APRS SSID, repeaters/hotspots and where and when
  the station was last heard.
- **Repeater & hotspot watch** – online/offline alerts, static and dynamic talkgroups, last traffic. With a
  BrandMeister API key you can also add/remove static talkgroups, drop dynamic groups, drop the current call
  or reset the connection of *your own* devices.
- **Statistics** – activity per hour/day, top talkers, busiest talkgroups, and BrandMeister's own per-talkgroup
  user history.
- **Check-in nets** – log weekly check-in nets (e.g. FinDMR TG 244, Estonia TG 248, Worldwide TG 91). Stations
  keying up in the net talkgroup appear in order of arrival and **rows never move**, even when traffic overlaps;
  overlapping keyups are marked, and a notice above the log shows when an already logged station transmits again. Click **Heard – log** (or type part of the callsign and press Enter) to give the
  station the next log number. The log uses the FinDMR sheet columns (NRO, callsign, RPT/HOTSPOT, KUNTA,
  Lisätietoja, Oper); RPT/HOTSPOT comes from the BrandMeister device (repeater callsign and city, or TetraPack / POC / Fusion / Open DMR / Hotspot by link type). With the optional
  [Google Sheets script](sheets/README.md) (step-by-step guide and copy buttons for the script files in the app:
  Check-in → Google Sheet → Help) entries go straight into the shared sheet and several operators can
  log at once (personal keys via one-time pairing codes, signed requests); without it, **Copy new rows** puts
  the rows on the clipboard ready to paste. Finished rounds are saved as CSV.

![Statistics](docs/screenshot-stats.png)

### APRS

- **APRS messaging** – see all APRS messages to and from every SSID of your callsign (including DMR ↔ APRS
  messages through the BrandMeister APRS gateway) and reply directly from the app. The number of new messages is
  shown after the APRS tab name; a desktop notification can be turned on in the APRS settings.
  Optionally messages, acks and command replies are also transmitted on the radio
  (APRS → Settings → Messages → APRS messages on the radio; route automatic / APRS-IS / radio / radio and APRS-IS, off by default).
  *Show all heard traffic* also lists messages to other stations, bulletins (BLN) and their acks heard on the radio,
  dimmed; they are never acknowledged and raise no alerts.
- **SDR dongle without a radio** – an inexpensive RTL-SDR USB dongle (RTL2832U or RTL2838U chip, any brand), an Airspy R2 or an Airspy Mini listens to APRS (2 m, 70 cm or
  the satellite frequency), aircraft (ADS-B, 1090 MHz), aircraft text messages (VDL2 around 137 MHz and classic ACARS around 131 MHz), ships (AIS, 162 MHz), shortwave or FM voice on 2 m and 70 cm (see [HF](#hf)). Plug it in, open *App → SDR dongle* and choose what it listens to; the
  app starts the bundled decoders in the background. An APRS dongle works like a receive-only radio: map, iGate, coverage and
  *Am I heard?*. Aircraft appear on the map's aircraft layer and messages in the Monitoring tab and
  in the aircraft's details; one dongle can also do both in turns, or listen to VDL2 and ACARS in turns. With two dongles you can listen to both all the time. The app picks the VDL2 and ACARS channels by home location, and you can
  choose them yourself or add your own frequency in the dongle's advanced settings (at most 8 at once); the app picks the mode from the frequency and tells you if the channels do not fit in the same band. The status shows which channels carry traffic. Ships appear on the map's ship layer and in the Monitoring tab. One use per dongle at a time, several dongles can run side by
  side. You can see the dongle's status and change its use in the HF and Monitoring tabs too. *Test the dongle* checks it and makes a report
  you can copy. Older tuners work within their limits: an FC0013 hears aircraft less well and an FC0012 does not reach 1090 MHz; the app tells you. On Windows an RTL-SDR dongle needs the
  WinUSB driver once (the app shows the steps with Zadig); an Airspy needs no separate driver. On Linux the distribution's rtl-sdr or airspy package
  gives the permission. The dongle never transmits.
- **The whole 2 m band with one dongle** – choose *Whole 2 m band: APRS, satellites and listening* as the dongle's use. It then hears 144–146 MHz
  at once: APRS stations (144.800 MHz or your country's frequency) and satellite APRS (145.825 MHz) are decoded to the map all the time, and meanwhile you can
  listen to any 2 m frequency in the HF tab and watch the waterfall. Satellites are a radio of their own in the APRS part, so you can show only them on the map.
  The dongle's card tells you if the computer cannot keep up with the samples.
- **Sound-card radio without other programs** – radio type *Sound card, packet 1200 (the app's own Direwolf)* for a radio
  whose audio is connected to the computer's sound card (e.g. Yaesu HRI-200, SignaLink, Digirig or the radio's USB audio).
  The app starts the bundled [Dire Wolf](https://github.com/wb2osz/direwolf) in the background and writes its settings:
  you choose the sound card (input and output), the speed (1200 VHF/UHF, 300 HF – on HF seven parallel demodulators tolerate mistuning) and how the transmitter is keyed – with
  radio control (rigctld, e.g. HRI-200), a serial port RTS or DTR line (e.g. Digirig Mobile), the sound card's CM108 GPIO (Digirig Lite, AllScan) or
  VOX. The status shows the audio level (good is about 30–70) and errors in plain language (e.g. the sound card is used
  by another program). Only one program can use a sound card at a time: close NeoAPRS or Graywolf if they use the same
  card. macOS asks for microphone permission the first time (the sound card input). The radio status shows the audio
  level of heard packets (last and average). *Audio levels…* adjusts the sound card's input and output level directly on
  Linux (ALSA mixer); on Windows and macOS it opens the system sound settings. *Test transmit* sends a short status packet
  without a digi path to check keying and output level.
- **KISS server for other programs** (APRS → Settings → Radio and connections) – when BM Monitor owns the radio, other
  programs (e.g. NeoAPRS) can use it over KISS TCP, default port 8002. Every heard packet and the app's own transmissions
  go to the clients, and their frames are transmitted on the radio (at most one every 2 s; optionally receive only).
  By default only from this computer (127.0.0.1); the local network can be allowed separately, with a warning.
- **GPS receiver** (APRS → Settings → Position and beacon) – any GPS that sends standard NMEA 0183, not tied to one model: a USB
  stick or Bluetooth GPS as a serial port (speed detected automatically), gpsd (Linux, Mac) or NMEA over the network
  (TCP, e.g. a phone GPS-sharing app). Shows fix, satellites, HDOP, locator, altitude, speed and course. The beacon can
  send the GPS position, and the home location can optionally follow the GPS when you have moved 1–25 km (weather alerts,
  lightning and distances move with you).
- **SmartBeaconing** – with the GPS position the beacon is sent more often the faster you move (fastest interval 1–5
  min from a chosen speed), always on a clear turn (at least 30 s apart) and at the normal interval when stationary;
  while moving it includes course, speed and altitude.
- **Distance and bearing on the APRS map** – every map popup shows the distance and bearing from your GPS position (or
  home); the 📏 tool measures distance and bearing between points you click, ⌖ centres the map on your position, and
  your GPS position is shown as an arrow pointing in your direction of travel.
- **APRS station card and followed stations** (APRS map popup → *Station card*) – one window with the station's track on a
  map, speed, altitude, comment, how your own radio heard it, the latest packets and your messages. *Follow* a station to be
  notified when it is heard again, starts moving, arrives in or leaves an area you choose, or goes quiet. Followed stations
  have a star on the map and a table of their own. The card also tells which radio or program the station uses, and the
  **listening frequency** given in its comment, which a CAT-controlled radio can be tuned to with one button (shift and CTCSS included).
- **Messages sent when the station is heard** (*When* in the message form, or the station card) – the message waits for 6 h to
  7 days and is sent when any packet from the recipient is heard. If it is not acknowledged, the app tries again the next time
  the station is heard. You are notified when it is delivered or expires.
- **Own listening frequency in the beacon** (APRS → Settings → Position and beacon) – a fixed frequency or the frequency of a
  CAT-controlled radio at the start of the comment as `145.500MHz`, which many APRS radios can tune to with one press.
- **APRS queries** – the app answers other stations (`?APRSD` stations heard direct, `?APRST` the path the query took, `?APRSH`
  callsign, `?APRSM`, `?APRSO`, `?APRSP`, `?APRSS`, `?VER?`), and you can ask others the same from the station card or the message
  form's services. The number of replies is limited, and answering can be turned off (APRS → Settings → Messages).
- **My objects** (APRS → My objects, or press and hold / right-click the APRS map) – mark a place for others, for example an
  event, a meeting or an obstacle. You choose the name, symbol, comment, how long it is valid, the repeat interval and whether it
  is sent by radio, to APRS-IS or both. When you remove the object or its time ends, the app sends a removal packet.
- **LoRa APRS** (433 MHz, experimental) – a LoRa device that offers a KISS port on the network or over USB (e.g. an ESP32 board
  with CA2RXU's iGate firmware) is added as a radio whose use is *LoRa APRS*. Stations heard by it carry a LoRa tag on the map.
  LoRa is a band of its own: the transmit path is short, and the digipeater does not repeat LoRa packets unless you choose so.
- **APRS emergency alerts** (APRS → Settings → Alerts) – the app alerts you when a station sends its position in an emergency
  state (Emergency in the radio's menu, or `!EMERGENCY!` in the comment), by default during quiet hours too. The app does
  not contact the authorities: if the emergency is real, call the emergency number.
- **APRS bulletins and groups** (APRS → Bulletins and groups): bulletins (BLN0–9), announcements (BLNA–Z) and group
  bulletins (e.g. BLN1WX) heard on the radio and – from nearby senders (by callsign country, 300/1000/3000 km) or the
  groups you choose – from APRS-IS, on one board (repeats merged, newest text replaces). Send your own bulletin on the
  radio, APRS-IS or both: repeated at once, after 2 and 10 min and then every 20/30 min for 1–24 h. **ANSRVR group
  messages**: join a group, send to all members (one message per 30 min as ANSRVR allows), membership kept alive
  automatically, and incoming group messages are marked with the group name among APRS messages.
- **Own station: beacon and iGate** (APRS → Settings → Position and beacon, and iGate and digipeating) – the app can replace NeoAPRS or Graywolf entirely. The *position
  beacon* sends your home position (or the GPS position) with the chosen callsign (empty = APRS-IS login), symbol and comment every 10–240
  minutes on the radio, to APRS-IS or both; path and position precision (exact / ~200 m / ~2 km / ~20 km) can be chosen,
  *Send now*. The *iGate* passes packets heard on the radio to APRS-IS over the app's own APRS-IS connection (qAR, or qAO when APRS-IS → radio is off; login
  and passcode needed). Only amateur radio callsigns are gated: the callsign must have a valid shape and an
  ITU-allocated prefix (e.g. Q5VAN-7, tactical names and N0CALL are rejected; rejected stations are listed in the status). Not gated: NOGATE and RFONLY packets, packets from the internet, third-party packets, your own,
  or the same packet again within 30 s. Optional *network → radio* (off by default) transmits APRS-IS messages and acks to
  stations heard on the radio (directly or via a digipeater) within 10/30/60 min that are not on APRS-IS themselves:
  third-party format (`}`), each message once and not if it was already heard on the radio; at most 2–10 messages per
  minute and 3 to the same station. No other positions are gated to the radio; as the iGate guidelines recommend, only
  the message sender's fresh position (under 1 h) follows the message, once per 30 minutes (option, on by default). Both directions have a block list and an optional allowed-only list
  (OH2ABC, OH2ABC-7, OH2ABC-*); the amateur callsign check is always on.
- **Fill-in digipeater** (APRS → Settings → iGate and digipeating, off by default) – repeats packets whose first path hop is
  WIDE1-1 (the sender was heard directly) as `MYCALL*,WIDE1*`, and packets routed via the beacon's callsign. A viscous
  delay (0/2/5/10 s) lets a wide-area digi go first; the same packet is not repeated again within 30 s, at most 10–40
  packets per minute, only amateur callsigns (the same check and block list as the iGate). Needs a radio allowed to
  transmit; don't use it together with the TNC's own DIGIPEAT.
- **APRS symbols as icons** – the beacon symbol is picked from icons (search, Common, all symbols of the primary and
  alternate table). Alternate-table symbols can carry an overlay letter or number (e.g. iGate R&); a hint explains the
  usual meanings. Stations on the APRS map use the same symbols (can be switched back to simple markers).
- **APRS settings in six groups** – Radio and connections, Position and beacon, iGate and digipeating, Messages, Map and
  layers, and Alerts. The menu on the left shows each group's status, and a group opens as cards: each card has its switch
  in the header, and a feature that is off shows only its title and status. Help appears in the help column on the right
  (on narrow screens behind the i button). Changes are saved automatically. The beacon and messages sent by radio share
  one transmit path (Radio and connections → Radio transmission). The same layout is used for the settings on the App, Logs,
  Winlink, BrandMeister, Feeds, Propagation and Activations tabs; the log service switches save immediately.
- **Map trails and smooth movement** – a trail of 5 min – 6 h can be chosen separately for ships (Ships ▾), aircraft
  (Aircraft ▾) and APRS stations (menu in the title). Aircraft move smoothly on the map from their last speed and track
  (at most 60 s after the observation; can be turned off), and an aircraft on the ground is turned by its heading.
- **Only those heard by your own receiver** – this choice in the *Ships ▾* and *Aircraft ▾* menus shows only the ships or aircraft
  that your own receiver has heard. When your own receiver listens to aircraft, clear the choice to also see aircraft from the
  internet; the Monitoring tab and the aircraft card tell which source the data comes from.
- **Radios and TNCs** ([compatibility table](docs/COMPATIBILITY.md), guides: [FTM-310 + SCU-20 on Linux](docs/GUIDE-FTM310-LINUX.md),
  [Direwolf + Digirig](docs/GUIDE-DIREWOLF-DIGIRIG.md)) – one or more radios at the same time (APRS → Settings → Radio and connections): **KISS TCP** (Graywolf,
  Dire Wolf; default `127.0.0.1:8001`), **KISS TNC on a serial port** (USB or Bluetooth, e.g. Mobilinkd, Kenwood TH-D74/D75
  in KISS mode), **Kenwood TM-D710 / TH-D72** and **Kantronics KPC-3+** (experimental: the TNC is switched to KISS mode
  automatically), **TNC-2 text mode** for older Kenwoods without KISS mode such as the TH-D7, TM-D700 and TS-2000
  (experimental: the program turns monitoring on and reads heard packets as text lines; optional transmitting with the
  UNPROTO and CONV commands), **Yaesu FTM (receive only)** – FTM-100/300/310/400/500 with a PC cable (e.g. SCU-20 or
  SCU-56) to the DATA jack, radio menu COM PORT: SPEED 9600 and OUTPUT: PACKET; the app reads the APRS packets the radio
  hears and never writes to the radio –, **AGWPE** (Dire Wolf, soundmodem) and a **simulated radio** for testing. For a radio on a sound card use
  the app's own Direwolf (above) or a separate Graywolf, Dire Wolf or NeoAPRS. Of the radios on one band, the first connected one that is allowed to transmit does the transmitting.
  **Transmission by band** (APRS → Settings → Radio and connections): set the use of each radio to VHF, UHF, LoRa, HF or satellite. With several bands you
  choose the beacon, messages and transmit path per band, and on which bands the digipeater repeats packets heard there (e.g. from VHF to UHF).
  A message goes out on the band where the recipient was last heard. Packets heard by a **satellite radio** (145.825 MHz, path ARISS) go to the map
  and the network; the beacon, messages and repeating a packet on a terrestrial band are off by default, and the digipeater never repeats on the
  satellite frequency. If radio control reports 145.825 MHz, the beacon, digipeater and iGate transmissions wait. Types are
  grouped by what you have (radio or TNC on a serial port · your own program on the network · no radio), each with a short
  hint. **Find my radio** goes through the serial ports by listening only (sends nothing, RTS and DTR low) and tells which
  port and speed gives KISS packets, Yaesu FTM packet output or text; a found port can be added as a radio. **Radio control** (Hamlib) per radio:
  your own rigctld (e.g. alongside NeoAPRS or flrig) or BM Monitor starts rigctld for a model and CAT port; *Test* reads
  the frequency and mode. A cable whose RTS line keys the
  transmitter (e.g. Digirig Mobile) is chosen in the same place.
  **The Radios menu** (top bar, 0.51) shows every radio in use: status, frequency, mode, signal and the keys BAND, V/M, MODE,
  APRS and ▲▼. Click a radio's display to open its **panel**: an S-meter, tuning knob, bands and memory list for an HF radio,
  a front panel (A/B, TONE, RPT) for an FM radio and a handheld with a keypad on a phone. Hamlib tells what the radio can do,
  and other keys are left out. Memory channels, the last frequency of each band and A/B are stored in the app. The panel never
  keys the transmitter. The radio type *Radio control only (CAT)* is for a radio not used for APRS (e.g. an HF radio).
  **APRS frequencies:** each radio has its own editable list (memory channels ticked *APRS*). Your country's 2 m frequency is
  ready, and on HF 7.0476 USB, 10.1476 USB and 14.103 LSB (outside Region 1 only the ones used there). When radio control
  says the radio is elsewhere, the beacon, digipeater, iGate transmissions and messages wait; another radio on the same band
  carries on with them. The beacon settings and *Am I heard?* say why the beacon is waiting, and a button takes the radio back to
  the last APRS frequency used. The beacon goes out about 10 seconds after the return if it was due. Repeater shift and split are not available on an APRS frequency. The radio is the truth: turning the
  dial by hand shows within seconds and is never undone. The frequency is not changed within 5 seconds of the app's own
  transmission or while the radio says it is transmitting. If the radio control does not allow changes
  (e.g. a bridge that only keys the transmitter and reports a fixed frequency), the frequency is just shown with the reason.
- **APRS services** – the message form's *Services* menu fills in the recipient and the start of the command and says what
  to add: APRS Thursday (ANSRVR: greeting `CQ HOTG`, keep membership `K HOTG`, leave `U HOTG`; check in without a broadcast
  to APRSPH `HOTG`), an ANSRVR group message, APRS OTA (aprsota.org: `CQ`, `CHASE`, `HOST`), APSPOT (own activation,
  activations now), email through EMAIL-2 (at most 67 characters including the address; shortcuts; `GET` fetches messages
  that were not acknowledged) and a pointer to BM Monitor's own bot from the radio.
- **Character counter** – above the message field you see the length of the text that will be sent (one APRS message is at
  most 67 characters). A longer message is split into at most three messages; the counter shows how many (the parts as a
  tooltip) and warns if the end would not fit.
- **APRS map** – built from the packets your radios hear.
  Map layers (24 h / 7 days / 30 days): **RF coverage** – a heat map of where your station hears packets
  directly and via digipeaters; **APRS stations** – the latest position of stations heard on the radio (stations an iGate relays to RF are shown
  hollow and not counted in RF coverage); **Digipeaters** – click one to see the area heard through it;
  with two or more radios in use, the map can be limited to the packets one radio heard, and *Radio comparison* shows what each radio
  heard and which stations only it heard (handy for comparing antennas; a packet heard by two radios is stored once);
  **Weather stations** – temperature, wind, humidity, pressure and rain; **Objects** – objects and items (e.g. repeaters);
  **APRS-IS stations** – optional, stations and objects from APRS-IS around your home (radius in the settings). Stations from the network are
  dimmed, and a station your own radio has heard is shown only once, where the radio heard it. **The filter** (*All packets*, *Heard
  directly*, *Heard via digipeater*, one radio or one digipeater) applies to every APRS layer: when it is on, the map shows only what your
  own radio has heard that way, weather stations and objects included, and the APRS-IS layer is hidden. **Ships (AIS)** – optional,
  ships around your home from Fintraffic Digitraffic (Finland and the Baltic Sea, no key) or aisstream.io (worldwide, free key);
  the ship types are chosen from the *Ships* menu above the map, and moored/anchored ships can be hidden.
  A ship's details also show its port call (Finnish ports: in port now with departure time, or next port and ETA) and in
  winter the icebreakers' status (whom they assist) and the icebreaker routes as dashed lines (Fintraffic Digitraffic).
  **Trains (Finland)** – optional, running trains in the map area (label such as IC 9 or R 9871; the card shows origin and
  destination, speed and operator), refreshed every 15 s. **Road weather cameras (Finland and Sweden)** – optional, road camera images (zoom in).
  Fintraffic Digitraffic and Trafikverket.
  **Weather warnings** – optional, the areas of warnings in force in yellow, orange and red (dashed line = starts later). Click an area
  to see every warning for that place. The source is the one chosen in *Services → Weather warnings* (Finnish Meteorological Institute,
  MeteoAlarm, NWS or Environment Canada); the alerts themselves do not have to be on. Some MeteoAlarm countries use area codes: the app
  then downloads the area boundaries once from MeteoAlarm's own file (about 31 MB).
  **Aircraft (ADS-B)** – optional, aircraft around your home (25–450 km) from adsb.fi or adsb.lol (worldwide, no key) or from your
  own receiver on the local network (Radarcape, dump1090, readsb, tar1090) or an SDR dongle in the computer. The icon follows the aircraft type (wide-body, jet, turboprop,
  helicopter, light aircraft, glider; adjustable size), with the callsign, type and flight level (e.g. FL370) next to it;
  clicking opens a card (altitude, speed, track, climb, squawk, distance, *Follow aircraft*). The *Aircraft* menu has an altitude filter
  and hides aircraft on the ground. Optional alert on emergency squawks 7700 (emergency) and 7500 (hijack), and separately 7600 (radio failure). Tables of digipeater shares and the most
  common paths, and an alert when a known digipeater or a station you choose (e.g. an iGate) goes silent –
  only while your own reception works. Base map © OpenStreetMap contributors (tiles fetched through the app
  with its own User-Agent and cached; the tile URL can be changed).
- **Offline map** (APRS → Settings → Map and layers → Offline map) – download a vector map per country (detail down to
  streets and villages, zoom 14; e.g. Finland about 1.1 GB, Denmark 0.3 GB) and choose *Map base (APRS map and Propagation): Downloaded map*.
  All countries of the world are available, grouped by continent and searchable by name; the largest countries
  (e.g. USA, Canada, Russia, China, Germany, France, Brazil) come in parts, and *Show* outlines a map's area on the APRS map.
  The APRS map and the Propagation map then work without a network connection, also on phones and tablets on your local network, in light and dark
  themes and with place names in the selected language where available. A coarse map of the whole world (45 MB) is
  always included. Maps are built from Protomaps' OpenStreetMap basemap and downloaded from this project's GitHub
  release *maps*; downloads resume after an interruption and are verified with SHA-256.
- **Radio commands** – send `CMD`, `TG244`, `WHO OH2ABC`, `NOW`, `WX`, `RST`, `ECHO` or a feed command from your
  radio (DMR, or FM with APRS messaging) and get the answer back as a text message (in Finnish also `OHJE`, `KUKA`, `NYT`).
- **News feeds → messages to the radio** – new RSS/Atom/JSON Feed items sent to your radio as short text messages.
- **APRS-IS sending on/off** – one switch for all APRS-IS sending (feeds, alerts to the radio, command replies and your own
  messages) in *APRS → Settings → Radio and connections → APRS-IS connection*.

### Winlink

Winlink email through the free **Pat** client ([getpat.io](https://getpat.io/)), which handles the Winlink account and the
connections (internet/telnet, packet, ARDOP, VARA). The Winlink tab uses Pat's web API (`pat http`, default
`http://localhost:8080`): inbox, outbox, sent and archive, reading (attachments are downloaded as files), new message and
reply, archive and delete, **Fetch mail now** (sends outgoing and fetches incoming messages through Pat's connect alias,
default `telnet`; next to the button you can pick any of Pat's connect aliases, e.g. a packet gateway or an HF ARDOP/VARA
station set up in Pat) and optional automatic fetching (30 min – 12 h; a warning is shown if the chosen connection goes
over radio, as it then transmits unattended). A new message can raise a desktop notification and a
text message to your radio (`Winlink: <sender> - <subject>`). Your Winlink email address (`CALL@winlink.org`) is shown
with a copy button. **Gateway monitoring** for your own Winlink gateway (RMS), near the bottom of the Winlink tab (the section heading shows
the gateway's state, and the tab gets a mark when it stops reporting): BM Monitor fetches Winlink's gateway list
through Pat (hourly by default) and shows whether the gateway is listed, when it last reported and its channels; it alerts
(desktop, optionally radio) when the gateway has not reported within the set time (3–24 h, default 4 h) or drops off the
list, and tells you when it is back. The gateway itself runs on gateway software (RMS Packet, BPQ32/LinBPQ); setting up
your own packet gateway (licences, Winlink approval, hardware and software): [docs/WINLINK-GATEWAY.md](docs/WINLINK-GATEWAY.md).
**Radio connections to the log** (*Winlink → Settings → Log*, on by default): successful packet, ARDOP, VARA and PACTOR
connections to gateways are read from Pat's event log (`eventlog.json`) into the Log tab – gateway callsign, time,
frequency and mode (ADIF: PKT, ARDOP, DYNAMIC/VARA HF, PAC). Telnet connections are not logged; this works when Pat runs
on the same computer. **Radio command** `WL` / `WL FETCH` as an APRS message to the app: number of unread messages, or a
mail fetch with Pat's default connection (own callsign only, see Radio commands). **Radio connections** (*Winlink → Settings → Radio connections*): packet (Direwolf or soundmodem on its
AGWPE port, a Kenwood TNC), ARDOP (ardopcf), VARA HF, VARA FM and PACTOR, each with a name, a target (gateway or station,
packet also via a digipeater, `OH2DIG/OH2ABC`) and an optional frequency; *Choose gateway…* lists the nearest gateways
of that type from Winlink's list. BM Monitor writes the settings to Pat (Pat's own config and reload API) and creates a
Pat connect alias for each connection, leaving your own Pat aliases alone. The modem program runs separately, and *Test*
tells whether it answers. **Radio control** (Hamlib): your own rigctld (e.g. alongside NeoAPRS or flrig), or BM Monitor
starts rigctld for the chosen model and CAT port; *Test* reads the frequency and mode ("Radio answers: 14.1070 MHz
PKTUSB"). With a frequency set, Pat changes the radio's frequency for the session and restores it. The radio transmits
only when you start a fetch yourself. Note: NeoAPRS's built-in Direwolf has no AGW port for other programs – packet
Winlink needs a Direwolf of your own (NeoAPRS's radio type *Your own Direwolf*). **Position report** to Winlink (*Send
position*, or automatically once a day): your home location as the centre of a 6-character locator square (default),
a 4-character one or exact, with a comment; it goes out with the next fetch and Winlink shows it publicly on its map. The tab shows whether Pat is installed (with a link to
getpat.io if not) and running, with a **Start Pat** button; Pat can also be started together with the app. On Linux the
systemd user service `pat-http` is used if it exists:

```ini
# ~/.config/systemd/user/pat-http.service   (systemctl --user enable --now pat-http)
[Service]
ExecStart=/usr/bin/pat-winlink http --addr localhost:8080
Restart=on-failure
[Install]
WantedBy=default.target
```

Pat's API has no password, so keep Pat listening on `localhost`; devices on your LAN use Winlink through this app with its
access rights. The tab is hidden on computers where Pat isn't found (show it in *App → Appearance*). Pat's API is internal
and undocumented; the integration follows Pat 1.0.

![APRS map with ships](docs/screenshot-aprs.png)

### Logs

- **Contact log** – contacts (QSOs) are recognised from BrandMeister calls when you speak, another station answers and
  you speak again on a talkgroup (a check-in net exchange alone doesn't count), or have a private call; add them to the log with one click. Candidates wait (also across restarts)
  until you add or skip them, for at most 7 days. The same section can show a **repeater map** instead (*QSO log /
  Repeater map*): traffic on your monitored talkgroups during the last 30 minutes at the repeater or hotspot each
  speaker used (hotspots rounded to about 5–10 km), live transmissions pulsing with the callsign. The map area follows
  the country codes of your talkgroups (244 → Finland, 262 → Germany, 91 → world) or can be set to the world, Europe,
  a country or a saved view; on the world map countries are coloured by the speakers' DMR ID country. Device locations
  are fetched from BrandMeister only while the map is shown and cached for a month. Manual entries for any mode (SSB, CW, FM, FT8, D-STAR, C4FM, …;
  quick buttons plus all ADIF modes, RST defaults 59/599). Logs tab: search, filter by mode, edit, ADIF/CSV export.
  The log is stored locally; optional upload to **QRZ Logbook** (requires a QRZ subscription, XML level or higher),
  **eQSL** (free account; note that eQSL's interface does not accept passwords longer than 14 characters) and
  **HamQTH** (free; your own API key from HamQTH → Settings → Apps and API keys – *log upload provided by
  [HamQTH.com](https://www.hamqth.com/)*), **Wavelog / Cloudlog** (your own or a hosted server; API key and station
  profile, the Test button lists your profiles), **Club Log** (email and an *app password*; real-time upload one at a
  time, a queue of several goes as one batch; a rejected login stops uploading at once, as Club Log requires) and
  **HRDLog.net** (callsign and upload code; edits and deletions too). Contacts recognised from BrandMeister are marked as internet-assisted
  (ADIF `PROP_MODE=INTERNET`, also DMR/D-STAR/C4FM/M17 by default); each service can be set to skip them, since they do
  not count for most awards (Club Log skips them by default). The log can be filtered by propagation mode.
- **Car view** (`/car`, link *Car view* at the top; Settings → Car view): a large view for the car or the field on an
  iPad or phone – map with your position and APRS stations, the station talking now (or last) with its talkgroup, the
  previous talkers and messages (APRS messages and DMR text messages to you). Two layouts (map and panel / full-screen
  map), day/night, *Read aloud* (the device's speech reads new messages and optionally announces new talkers) and
  *Quick reply* (up to 6 replies of your own, sent as an APRS message). Your position comes from the device's location
  when the connection is encrypted (LAN HTTPS), otherwise from the app's GPS or home location; the screen stays on.
  Add it to the Home Screen: it has its own icon and opens straight into the car view. You can show road traffic
  messages, aircraft and ships around the car on its map (Settings → Car view): the car view then tells the app the
  device's position, and the app fetches them around it (instead of home, for 3 minutes after the last position).
  A road traffic alert in the message list (also the message sent to your radio) is a link: tap it to see the place on the map.
  Hide a message with ✕ (remembered on the device; Show hidden brings it back).
  Optionally also APRS messages addressed to everyone (CQ, QST, ALL): Settings → Car view.
  In Finland and Sweden optionally also road weather cameras on the map; there and in Lithuania **driving conditions** from the nearest road
  weather station (air and road surface temperature, road condition, wind, visibility; a red warning about slippery roads,
  also spoken if *Read aloud* is on), in Finland also trains. Fintraffic Digitraffic, Trafikverket and Via Lietuva.
  The size of text and sections (Very small, Small, Normal, Large) is chosen in the same place; a smaller size leaves more room for the map.
  The side panel scrolls when its sections do not fit; *Read aloud* and *Quick reply* stay visible.
  Optionally APRS-IS stations around the car (30 km): the APRS-IS filter follows the car's position.
- **Road traffic messages on the APRS map** (layer *Road traffic*): the active messages matching the Services tab's road
  traffic filters (radius, regions, roads, message types) as markers and road sections; a marker shows a short
  description, place, validity and details. Finland only (Fintraffic Digitraffic).
- **QSL cards** (Logs → QSL cards): printable labels (PDF, A4 sheets 3×8, 3×7, 2×7, 2×4 – e.g. Avery L7160/L7159/
  L7163/L7165) for paper QSL cards. Contacts with the same station share a label (date, UTC, MHz, mode, sent RST, QSL
  via); choose cards not yet sent, a date range or callsign, skip labels already used on a sheet, and mark the cards as
  sent afterwards. The contact form has *QSL card sent / received* and *QSL via* (ADIF QSL_SENT/QSL_SDATE,
  QSL_RCVD/QSL_RDATE, QSL_VIA), and received cards can count as confirmations in Awards.
- **Awards** (Logs → Awards): DXCC entities worked and confirmed per band and mode, grid squares on a map with VUCC
  progress (6 m, 2 m, 70 cm… and satellite), and a band × CW/phone/data grid. Choose which confirmations count (LoTW,
  eQSL, QRZ) and whether only direct radio contacts count (default: contacts via the internet, a repeater or EchoLink
  don't count for DXCC or VUCC). The entity comes from the callsign prefix (ARRL DXCC list from
  [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json)); a DXCC value from LoTW or an imported ADIF file takes
  precedence. The log form shows the entity as you type and marks a new entity or a new band. Everything is computed
  locally, offline too.
- **Contests** (Logs → Contest): contest mode gives new contacts the contest ID and the sent exchange (running serial
  number or a fixed exchange such as a municipality), the log form warns about a dupe while you type the call (dupe
  rule: same band and mode, same band, or once per contest), and *Download Cabrillo* writes a Cabrillo 3.0 file with the
  category headers for SRAL contests, Field Day and others. The exchange is also in the ADIF export (STX/SRX).
- **WSJT-X / JTDX / MSHV / JS8Call / FreeDV** (Logs → Settings): the app listens to WSJT-X's UDP messages (default 127.0.0.1:2237, or a
  multicast address shared with GridTracker/JTAlert). When you log a contact in WSJT-X it comes straight into this log
  and on to the log services you chose (once only); stations you decode appear on the Propagation map (from their
  locator, or the country from the prefix), also without an internet connection. The status shows the program,
  frequency, band, mode and decode count. Several programs can be used at the same time. JS8Call: version 2.5 or later with the WSJT-X
  compatible UDP server on. FreeDV: version 2.2 or later with *Enable QSO Logging*. Optional **highlighting** colours the stations whose
  country, band or type of transmission is still missing from your log in the WSJT-X window (*Accept UDP requests* in WSJT-X). Optional
  **replying** (off by default): the *Reply* button in the HF list asks WSJT-X to answer a station whose CQ has just been heard. The app
  always asks for confirmation, because transmission may start at once, and *Stop transmitting* ends it. The app answers no one unless you press the button.
  **Confirmations (QSL)** are fetched from **QRZ Logbook** (same API key), **eQSL** incoming cards (same account) and
  **LoTW** (username and password; no TQSL needed) and shown in the log's QSL column – matched by callsign, band and a
  time difference of at most 30 min; automatically every 12 hours or with *Fetch confirmations now*. Filter confirmed /
  unconfirmed / by service; the ADIF export includes confirmations. HamQTH's API offers no confirmations.
  **ADIF import** (*Import ADIF…*) brings in contacts from another logging program (e.g. Log4OM, N1MM+, WSJT-X): you see
  how many are new, already in the log (same callsign and band, ±15 min) or invalid before importing; imported contacts
  are not uploaded automatically. Contacts missing from your log can also be imported from your **QRZ logbook**.
  **PSK Reporter** (optional, off by default): logged direct radio contacts are reported to
  [PSK Reporter](https://pskreporter.info/) marked as coming from a log (the other station's callsign, frequency, mode,
  locator and time, plus your callsign and 4- or 6-character locator). Contacts via the internet, a repeater or
  EchoLink, contacts without a frequency, ones over a day old and ADIF imports are not reported; the same callsign at
  most once an hour, packets about every five minutes. A test mode sends to PSK Reporter's test receiver (nothing is
  published). The log shows the status (waiting / ✓ / skipped) and 👂 when the other station reported hearing you on
  the same band (PSK Reporter or RBN; requires Propagation to be on).

![Logbook](docs/screenshot-logs.png)

### Services and satellites

- **Open-data alert services** (each with its own on/off switch):

  | Service | Source |
  |---|---|
  | ⚡ Lightning near you (Nordic and Baltic countries) | Finnish Meteorological Institute (FMI) open data – covers Finland, Sweden, Norway, Denmark, the Baltic states and nearby areas |
  | ⚠ Official weather warnings for your exact location | FMI CAP warnings |
  | ☀ Space weather (Kp index, solar flares) | NOAA SWPC |
  | 🌌 Local aurora alert (magnetometers, darkness and cloud cover aware) | FMI magnetometer network |
  | ☢ Radiation monitoring | STUK (Radiation and Nuclear Safety Authority of Finland) or Safecast (worldwide volunteer network, CC0; alert from the median of fixed meters within the radius) |
  | 🚧 Road traffic announcements by radius, region or road number (Finland, Sweden and Lithuania) | Fintraffic Digitraffic, Trafikverket (Sweden, in the ready-made app packages) or Via Lietuva (Lithuania: roadworks, damage and restrictions, no accidents) |

  Messages are condensed to fit a single 67-character APRS/DMR text message, e.g.
  `Tie 101 Espoo, Kalevalantie: Liikennevalot, epäkunnossa` or
  `Keltainen liikennesää: lumi/räntä, to 14–pe 12 (30 %)`.
- **Satellite passes** – upcoming passes of the ISS and active amateur radio satellites (CelesTrak orbits, SatNOGS DB
  frequencies, SGP4) with visible ISS passes and alerts before rise. The *Satellites* tab shows them on a world map
  (position, ground track, coverage circle, day/night) with a sky plot of the next pass.

### Monitoring

- **Ships (AIS) and aircraft** side by side as lists sorted by distance. Ships come from the internet (Digitraffic or
  aisstream.io) and/or your **own AIS receiver**: a radio on a sound card, radio type *Sound card (app's own Direwolf)*
  with speed *AIS (ships, 9600)*. The radio needs a 9600 bps data output (not speaker audio) and the AIS channel
  161.975 or 162.025 MHz. Ships from your own receiver are also shown on the APRS map. The filter
  *All / Ships / Text messages / Navigation aids / Other* shows the ships and the messages heard by your own receiver
  together or separately. The *Heard* column tells when the ship's latest message was heard (for ships from the internet,
  the time of the position).
  Text messages include safety messages (AIS messages 12 and 14) and international texts sent as binary messages (6 and
  8). The line *Messages received* tells what else the receiver has heard: positions, ship details, base stations and
  navigation aids, and when each was last heard. *Navigation aids* are lights, buoys and other marks: the list and the map show the name, type and
  status, with a mark that is off position or has a light fault in red. *Other* shows in plain language, for example,
  weather data, port traffic signals, berths, area notices and base stations, if they are transmitted in your area.
  Rescue helicopters and aircraft and distress transmitters are always shown on the map when they are heard. The app does
  not replace navigation equipment. Aircraft have the emergency squawk alert (7700, 7500, optionally 7600). *Only those that sent text
  messages* shows only aircraft that sent an ACARS/VDL2 text message, with the latest message on the row.
  When only aircraft heard by your own receiver are shown, a *Heard* column replaces the source. The tab also holds the alert log.
- **Aircraft messages (ACARS/VDL2)** from your own SDR receiver on the local network: acarsdec, dumpvdl2 or vdlm2dec sends
  JSON messages to the app over UDP (default ports 5550 and 5555), or the app reads the TCP ports of acars_router in an
  ACARS Hub setup (15550, 15555, 15556). A searchable list, optionally only messages with text; an aircraft's latest
  messages also appear in its card on the APRS map. Messages stay in this app only (in memory, at most 500 in the list) and are not forwarded.
  The airline's name is shown under the flight number when the code is unambiguous. In *Aircraft ▾* you can choose to show the latest one, two or three
  messages at the bottom of the APRS map; a click opens the aircraft on the map. *Message types* chooses what is shown (for example only faults or
  position reports); the map and the list have their own choices. *Save messages to a file…* is a temporary tool for developing
  the interpreter: it saves the messages of the last hours and marks the ones that were not interpreted. Messages may contain names of people, so do not publish the file.
  A recognised message is explained in plain language (for example *Engine take-off report · Helsinki → Berlin*), and *Show details*
  opens it as a table. This happens in your own browser. Not every message can be interpreted and an interpretation can be wrong, so
  the original message is always shown. A long message is shortened, and *Show whole message* opens the rest. The parts of an
  incomplete message share one row, and a packed file split over several messages is put together once every part has been heard.
  Aircraft that report their position in a message also appear on the map's aircraft layer (violet, with the age of the position) and
  in the aircraft list, even when no ADS-B is heard. The status line shows the ground stations heard. With *Only messages with text* cleared, the
  list also shows VDL2 connections being opened and moved, logons to the air traffic control data link and the ground stations' own
  transmissions. Messages between air traffic control and pilots (CPDLC) and position reports to air traffic
  control (ADS-C) are shown when they come from the SDR
  dongle or dumpvdl2.
- **Reception by direction** shows how far your own receiver hears in each direction (12 directions; 24 h, 7 or 30 days), so you
  see the effect of the antenna and the terrain. The sources are aircraft (ADS-B), aircraft messages with a position, ships (AIS) and
  APRS stations heard directly, one radio at a time if needed. Only the direction, distance and hour are saved to disk, not the
  identities of aircraft or stations. Positions in messages are read while the program's page or window is open.
  *I changed the antenna…* marks an antenna change, and the program compares reception before and after it: distances by direction,
  the number of stations heard and messages per hour. The comparison uses the same times of day on both sides, because traffic varies
  during the day. At the bottom of the section, the *reception watch* tells whether you hear as well as usual at this time of day, and it can
  alert you if reception gets clearly worse (off by default). It relies first on fixed transmitters (AIS base stations, VDL2 ground stations),
  because they transmit equally often day and night.
- **GPS interference** gathers signs that satellite positioning does not work nearby: the accuracy reported by an aircraft drops, an aircraft
  sends a fault report about GPS or ADS-B, a ship loses its positioning or its position jumps, or the signal of your own GPS receiver
  drops suddenly. The summary shows observations, not the cause. An alert can be turned on (off by default).

### Propagation

- **Where you were heard** – live PSK Reporter reports of your FT8, FT4, JS8 and other digital transmissions and Reverse
  Beacon Network (RBN) spots of your CW/RTTY signal, drawn on a world map as great-circle lines coloured by band.
- **Which bands are open** – what is heard in your own 4-character locator square and where stations from there are heard
  (PSK Reporter), plus what the skimmers in your country hear (RBN); a *Bands now* table with reports, the farthest
  station and the main directions per band. Filters for time window, bands and mode.
- **VHF/UHF conditions** – the program's own approximate tropo estimate around your home, calculated from the Open-Meteo
  weather model (refractivity gradient in the lowest pressure levels, 72-hour outlook), the NOAA OVATION aurora oval,
  your own APRS station as a tropo meter (farthest station heard directly vs. usual) and the Kp index / aurora level.
- Layers like on the APRS map (heard me, HF and VHF/UHF reports, tropo estimate, aurora oval, day/night line) and
  optional alerts when 6 m, 4 m, 2 m or 70 cm opens from your area or the tropo estimate turns strong.
- The program subscribes only to reports about your own callsign and locator square (PSK Reporter MQTT feed by
  M0LTE, data by N1DQ) and logs in to RBN with your callsign; nothing is sent. RBN locations are derived from the
  callsign prefix at country level. For detailed tropo maps the tab links to Hepburn's tropo forecast.

![Propagation](docs/screenshot-propagation.png)

### HF
- **Who can be heard now** – one list of the stations others have just heard near you (default: within 1000 km of your home location):
  voice stations from the **DX cluster** and POTA and WWFF activations, CW and RTTY from the Reverse Beacon Network, digital modes from PSK
  Reporter and your own WSJT-X. Filters: voice, CW or digi, bands, time window, callsign or country. Each row shows the listener and its
  distance, the station's distance and direction, the comment and the activation reference. In the cluster and the RBN the listener's
  location is known only to the accuracy of a country.
- **Tune** – one button tunes a CAT-controlled radio to the spot in the right mode (LSB/USB for voice, CW, the radio's data mode for digi).
  If the station listens elsewhere (*UP 5*, *QSX 14210*), the app turns split on when the radio supports it, or tells you the transmit
  frequency. The previous station's split is turned off. The Activations list has the same button. The app never keys the transmitter.
- **Listening with the SDR dongle** – when *Listening* is chosen as the dongle's use (*App → SDR dongle*), the HF tab has its own
  receiver: frequency, the HF bands, 6 m, 2 m and 70 cm, and the modes FM, USB, LSB, CW, AM, FT8, FT4 and other digi. You hear the sound in the browser, also on other devices on
  your local network. The *waterfall* shows the signals around the frequency (1 MHz, 200, 40 or 10 kHz wide): click a signal and the dongle listens to it. FM has a
  squelch and quick choices for your country (calling channels, APRS, ISS). 2 m and 70 cm need an antenna made for them. FT8 and FT4 messages are decoded in the app: the country and new countries and bands are shown at once, and the stations
  are also added to *Who can be heard now* and the Propagation map. The speaker button in the list tunes the dongle to the station, and you can also choose the dongle in the list's *Radio* menu (receive only). Shortwave needs
  an HF antenna and a dongle with an HF input (for example RTL-SDR Blog V3 or V4, or DX Patrol); other dongles only hear frequencies above
  24 MHz (12 m, 10 m and 6 m). An Airspy R2 or Mini needs the SpyVerter converter for shortwave; its offset is taken into account automatically.
  The computer's clock must be right.
- **The SDR dongle as a receiver for WSJT-X, JTDX and JS8Call** – the app plays the dongle's sound into a virtual audio cable (on Linux the
  app creates it, on Windows [VB-CABLE](https://vb-audio.com/Cable/), on macOS [BlackHole 2ch](https://existential.audio/blackhole/)), and the
  digital mode program changes the frequency with the radio type *Hamlib NET rigctl* at 127.0.0.1:4542. The settings are shown in the HF tab.
  The dongle cannot transmit.
- **I still need** – new country, new band and new type (voice, CW, digi) are marked from your own log; *not yet confirmed* can be chosen
  instead. Alerts for a new country or band are optional (the same one at most once in 12 hours, at most six an hour).
- **Log QSO** opens the log form filled in, and **↺ from radio** reads the frequency and mode from the radio for any contact.
- **Report a station to the DX cluster** – only from the button; the app shows the node's reply. Some nodes require registration.
- **DX cluster** (HF → Settings): a ready list of nodes or your own address. The app logs in with your callsign and sends nothing to the
  cluster by itself. Off by default.

### Activations
- **On the air now** – POTA (Parks on the Air) and WWFF (World Wide Flora & Fauna) activations as a list: time,
  program, callsign, reference, frequency, mode, and distance and bearing from home. Filters: area (home country, within
  500 km, within 1500 km, a radius of your choice or the whole world), programs, bands and modes. The home country is derived from your home location, so
  the feature works in any country. Stations on your Friends list are always shown.
- **Planned** – advance notices from POTA and WWFF activators for the next two days in the selected area, with distance
  and bearing. The reference location comes from POTA park data or earlier spots; if it is unknown, references in your
  home country are shown.
- **Activators on the APRS map** – the APRS map layer *Activators (POTA, WWFF)* shows with a flag a station that has a
  running activation or one starting within 12 hours and whose APRS position was heard by radio or from APRS-IS (the
  program adds the callsigns to your APRS-IS filter). A dashed line shows the distance to the reference. Optional alert
  when the activator arrives at the reference (within 2 km of its point).
- **My activation (activation assistant)** – in the field the app suggests the nearest POTA park and WWFF reference
  from your GPS position (without GPS, from your home location) within 2–25 km; you confirm or pick another, and enter a
  SOTA summit by hand (SOTA's data needs SOTA's approval, so summits are not detected). While the activation runs,
  logged contacts get your own references (ADIF `MY_POTA_REF`, `MY_WWFF_REF`, `MY_SOTA_REF`) and the GPS locator, and a
  counter shows progress (POTA 10 contacts in the UTC day, WWFF 44 in total, SOTA 4). One press of *Announce* sends your
  spot to POTA and WWFF and an APRS object with the reference, frequency and mode on your beacon's route; ending the
  activation removes the object. The reference lists (POTA parks for the countries of your position and home from
  api.pota.app, the WWFF directory from wwff.co) are downloaded only when you press *Update reference lists* and then
  work offline.
- **Spot your own activation** – a POTA activation can be spotted **directly to POTA** (with POTA's permission) and a
  WWFF activation **directly to WWFF** (WWFF Spotline; the ready-made installation packages include the app's own key):
  the program checks the reference, shows its name and posts the spot under your own callsign (at most once a minute).
  WWFF checks a test spot without publishing it. A WWFF activation can also be added **as planned** to the WWFF agenda
  (When: Planned; start in local time, duration, band, mode and a PIN code for editing it on the WWFF website). Alternatively, and for SOTA, a form (program, reference, frequency, mode, comment) sends an APRS message to the
  [APSPOT](https://apspot.radio/) service, which posts it to POTA, WWFF and SOTA spots (pota.app, parksnpeaks.org,
  SOTAwatch). Requires registration with the destination service; APSPOT's replies are shown below the form. A test
  spot publishes nothing. The APRS message Services menu has the same APSPOT commands.
- **Alerts** – when a friend starts an activation, on a new activation matching your filters, or a day before a planned
  activation; on the desktop, on your phone and optionally to your radio as an APRS message.
- **One-click logging** – click a row to log the contact with callsign, band, frequency, mode and reference filled in.
  The log form also fills in the reference when you type the activator's callsign. References go to ADIF (POTA_REF,
  WWFF_REF, SOTA_REF).
- **JOTA-JOTI** – the dates of the Scouts' radio weekend, a reminder a week ahead and at the start, and tagging the
  weekend's contacts in the log (CONTEST_ID=JOTA).
- The tab badge shows the number of new activations matching your filters (★ = a friend among them).
- Activations are also a layer on the Propagation map. SOTA is not included: the SOTA API terms require prior approval.

### Tools

- **Repeaters and beacons** in Finland from SRAL's open list (automatic.sral.fi): voice repeaters, beacons, APRS
  digipeaters, ATV repeaters and data network nodes. Filters (type, band, mode, distance from home or GPS, QRV only,
  search), a list by distance (frequency, shift, access such as CTCSS or DMR color code, mode, bearing) and a map.
  The list is fetched at most once a day and kept on your computer. The same stations are an APRS map layer, and the
  car view can show the three nearest repeaters (App → Car view).
  The FM stations of the filtered list can be added to the CHIRP section's selection.
- **CHIRP – radio programming**: search repeaters from RepeaterBook in the area you choose (a country outside North America,
  a state in the United States; narrow by city, callsign or frequency), filter the results, tick the channels and make a CHIRP file for programming your own radio. The search needs
  your own RepeaterBook token (rbuapp_…), created on RepeaterBook's API Apps page and kept in the password store. Per
  RepeaterBook's terms, searches are manual only, results stay in the app's memory for at most 24 hours, at most 20
  searches a day, and RepeaterBook data is not shown on maps, in nearby searches or in the car view. Optionally Finnish
  repeaters from the SRAL list in the same file. Analog FM channels only. Data courtesy of RepeaterBook.com.
- **Line of sight**: terrain profile from your station to a repeater or any point (Open-Meteo elevation model, Earth
  curvature k = 4/3 and the first Fresnel zone): clear / Fresnel zone partly obstructed / blocked by terrain, the
  obstacle and the free-space loss. The repeater's antenna height comes from SRAL; repeater details link straight here.
- **APRS digipeater coverage** (on the APRS tab, above the settings): SRAL's registered APRS digipeaters compared with what your radio has heard (repeating /
  heard but no repeats / not heard) over 7 or 30 days.
- **Locator calculator**: locator (4/6/8 characters) ↔ coordinates, distance and bearing between two points.
- **BrandMeister status in the repeater list**: each DMR repeater shows whether it is connected to BrandMeister right now
  (BrandMeister Finland device list via SRAL) and when it last carried traffic in your watched talkgroups. The same mark
  is shown for the nearest repeaters in the car view.
- **openSPOT hotspots** (SharkRF openSPOT, openSPOT2, openSPOT3): device status (connector and talkgroup/reflector,
  RSSI, battery and Wi-Fi), call log with talker alias, quick call to a talkgroup (including the ones stored in the device),
  configuration profile change, DMR text messages and a backup of the active profile. Add the device with its address and
  web interface password (kept in the password store); it must be on the same local network. The openSPOT3 allows one
  connection at a time: when you open its web interface, the app steps aside and reconnects only from *Reconnect*.
  With the openSPOT3 also APRS messages through the device's own APRS connection, POCSAG pager messages with the device's
  own transmitter (queue and DAPNET connection state shown) and restoring a backup to a profile other than the one in use
  (backups contain no passwords). The openSPOT's APRS messages and DMR text messages also appear in the APRS tab's messages,
  and you can reply through the same device (*Send via*). The car view shows the hotspot status (connection, talkgroup, battery, talker).
- **DAPNET**: a pager message from DAPNET network (hampager.de) transmitters with your own DAPNET credentials (Tools → openSPOT →
  DAPNET; password in the password store). Sent only from the Send button after confirmation, at most once every 10 seconds.
- **Converters**: power (W, dBm, dBW), signal level (dBm, µV, S units for HF and VHF/UHF), SWR ↔ return loss ↔
  reflection coefficient, wavelength and dipole / ¼λ antenna lengths.
- The Propagation map has a **Beacons (SRAL)** layer: Finnish beacons and whether they have been heard in PSK Reporter
  or RBN reports (green = heard within the selected time window).

### App

- **Signal path** (App → Signal path) – a live diagram of your station: radios and devices, the app, and networks and
  services. A moving dot is a packet, and a broken connection is shown as a red dashed line and a ✕ with the reason.
  Click a part to open its settings. Only the parts in use are shown.
- **Am I heard?** (App → Am I heard?) – who has heard your own transmissions in the last day or week.
  *APRS:* which digipeaters repeated your packets and which iGate took them to the network, with distances and the share of
  transmissions heard for each of your stations. *DMR:* your latest transmissions on BrandMeister and the signal quality (RSSI, BER)
  if the repeater or hotspot reports it; otherwise it is taken from your own openSPOT if you use one. *HF and digital modes:* PSK
  Reporter and RBN reports by band for the last 6 hours (needs Propagation). The view transmits nothing. APRS-IS forwards only the
  first copy of a packet, so not every iGate that heard you is shown, and a transmission may have been heard even if nothing is known about it.
- **Trip watch** (Services → Trip watch) – when your station is moving, the app tells you what is ahead: road traffic notices
  (Finland, Sweden, Lithuania; the country follows your position), slippery roads and weather warnings. Shown in the car view, spoken
  (*Read aloud*) and, if you like, sent as a text message to your radio. The position comes from the car view device, the app's GPS or
  your own radio's APRS packets. The destination is optional: type it in the settings or long-press the car view map. No route is
  calculated: the app looks in the direction of travel (accidents and closed roads over the chosen distance, roadworks within 15 km).
  Each thing is told once, and radio messages have a minimum interval.
- **Installation check** (App → Installation check) – goes through the features in use and tells you in plain language
  what is missing and how to fix it, with a link to the right setting: your callsign and home location, the BrandMeister,
  APRS-IS and internet connections, the computer's clock (compared with GitHub's server time; FT8 needs better than one
  second), the password store, disk space, radios (connection, packets heard, audio level), control of every radio (Hamlib), Direwolf, Pat, log
  services, WSJT-X, GPS, openSPOT, AIS/ADS-B/ACARS and errors from services and feeds. Features that are off are not
  checked. The number of problems shows as a badge on the App tab, and the result is included in the support package.
- **Help and troubleshooting** (the **?** button at the right end of the tab bar, the ⋯ menu or the <kbd>?</kbd> key) –
  *Where do I find…?* searches the program's settings and help texts in the selected language and takes you straight to
  the setting (opens the tab and section and highlights the field). *Troubleshooting* has ready-made topics such as
  *Messages don't reach the radio*, *Radio doesn't transmit*, *iGate doesn't gate* or *Update fails*: each one checks the
  program's current state (connections, settings, latest errors) and shows what is OK ✅, what is wrong ❌ and a link to
  the right setting. Everything runs locally without AI; nothing is sent to the network.
- **Backups** (App → Backups) – the program copies the settings and the contact log once a day if something has changed, and
  before an update. It keeps the seven newest copies and one per month for half a year. A copy also has the log in ADIF format.
  You can restore the settings or the log from the list; the current log is first saved as a copy of its own. Copies can
  also go to a folder of your own (another disk, a network drive or a cloud folder) and be taken to another computer. *Settings to a
  file* saves only the settings. Keys and passwords (BrandMeister API key, APRS passcode, logbook service keys) are never
  written to the copies; restoring keeps the current ones. Only available on the program's own computer. If the settings file or the
  log is damaged, for example after a power cut, the program starts with the previous intact version and tells you about it.
- **Browser access on the local network** (App → Browser access on the local network, off by default) – use the
  program from your phone, tablet or another computer on the home network. Remote devices log in with a password
  (at least 8 characters); choose *Full access* or *View only*. A remote device can never close or update the program,
  change keys, passwords, server and feed addresses or these settings, or download the feedback log bundle. The page
  lists every address of the computer with its adapter name (virtual and VPN adapters marked, plus
  *computer-name.local*) and a QR code for each. A login survives restarts and updates for 30 days; *Log out remote
  devices* or a password change invalidates every login. Instead of the password a device can also be connected by
  approval: *Ask for approval on the app's computer* on the sign-in page shows a four-digit code, and the app's own
  computer gets a prompt with the same code (Allow / Deny). A request expires in two minutes, and one address can make at
  most five requests in ten minutes. On Windows the page shows the firewall status and an
  *Allow in firewall* button (asks for administrator approval; the rule also covers the encrypted port). If the port is
  changed, the page offers *Update firewall rule*, which replaces the old rule. The program also listens on IPv6, and the
  computer's permanent IPv6 addresses are listed and marked IPv6. The connection is unencrypted HTTP – never forward the
  port to the internet.

  **As a home screen app:** on iPad and iPhone, Safari *Share → Add to Home Screen*; on Android, Chrome *⋮ → Install
  app*. The icon (named *HAM Monitor*) opens the program full screen without the browser bars, respecting the screen
  edges and touch sizes. The home screen app logs in once on its own. Talkgroup listening on LAN devices goes through the
  program (iPad Safari cannot open the Hoseline connection directly).

  **Notifications to phone and tablet (Web Push):** *App → Notifications to phone and tablet → Turn on notifications on
  this device*. The program sends the same notifications as desktop notifications (service alerts; friends and devices
  when *BrandMeister → Settings → Friends list → Desktop notification* is selected; APRS messages when *Desktop notification for new APRS messages* is
  selected) even when the page or app is closed. Needs the encrypted connection (HTTPS, below); on iPad and iPhone,
  notifications work only in the app added to the Home Screen (iPadOS/iOS 16.4 or later). Per device you can choose alerts
  and APRS messages, send a test notification and remove the device. Notifications travel end-to-end encrypted (RFC 8291)
  through the device maker's push service (Apple, Google, Mozilla); the program must be running.

  **Quiet hours:** *App → Quiet hours* mutes alerts for the period you choose (e.g. 22:00–7:00): no notifications, sounds or
  text messages to the radio. Alerts stay in the alert list with a 🌙 mark, and one summary arrives when the period ends. Red
  weather warnings always come through. All other alerts wait, including the radiation alert and aircraft emergency codes.
  APRS messages addressed to you and the car view's speech work as usual.

  **Encrypted connection (HTTPS, optional):** the program creates its own local certificate authority (the `tls` folder
  in the config folder, valid for 10 years) and a server certificate for the computer's addresses and names; the
  encrypted port is the LAN port + 1 (default 8767), and the plain address redirects to it. Download the CA on the device
  from `http://<computer>:8766/bmmonitor-ca.crt` (QR code on the page) and mark it trusted – on iPad and iPhone
  *Settings → Profile Downloaded → Install* and *General → About → Certificate Trust Settings*. The page shows the CA's
  SHA-256 fingerprint for checking. The certificate is renewed automatically when the computer's addresses change. The CA
  is only good for this program, and its private key stays on this computer.

  **Away from home (Tailscale):** install [Tailscale](https://tailscale.com/download) on the program's computer and on the
  iPad or phone with the same account (free for personal use). The program detects Tailscale (`tailscale status`), shows
  the computer's Tailscale address (100.x.x.x) and Tailscale name (MagicDNS) first in the address list with QR codes, and
  adds them to the encrypted connection's certificate – the CA does not need to be installed again. Add the home screen
  app from the Tailscale address: the same icon works at home and away while Tailscale is on on the device (the home
  screen app is tied to the address it was added from; turn notifications on again in the new icon). The guide is also in
  the program: *App → Browser access on the local network → Use away from home*. Notifications arrive anywhere even
  without Tailscale. Never forward the port to the internet.

### Always-on computer (Linux, Raspberry Pi)

Alerts, LAN access and gateway monitoring work best when the program runs all the time. On a Linux computer or a
Raspberry Pi it can run as a systemd user service without a screen:

1. Install: on x86_64 the release `MonitorForBrandMeister-<version>-linux-x86_64.tar.gz`, on a Raspberry Pi 4/5
   (64-bit Raspberry Pi OS) `…-linux-arm64.tar.gz` (Direwolf and the SDR decoders included); on others the Python package: `python3 -m venv ~/bmm && ~/bmm/bin/pip install monitor_for_brandmeister-<version>-py3-none-any.whl`.
2. Service `~/.config/systemd/user/bmmonitor.service`:

   ```ini
   [Unit]
   Description=Monitor for Amateur Radio
   After=network-online.target

   [Service]
   ExecStart=%h/bmm/bin/monitor-for-brandmeister --browser --no-browser
   Restart=on-failure

   [Install]
   WantedBy=default.target
   ```

   (with the tar package `ExecStart=%h/monitor-for-brandmeister/monitor-for-brandmeister --browser --no-browser`)
3. `systemctl --user daemon-reload && systemctl --user enable --now bmmonitor`, and so that it starts without a login,
   `sudo loginctl enable-linger $USER`.
4. Configure it in a browser: first on the computer itself (`http://localhost:8765`) or through an SSH tunnel
   (`ssh -L 8765:localhost:8765 pi@raspberrypi.local`), then turn on LAN access.
5. Away from home: **Tailscale** (or another VPN) on the computer and the phone (see *Away from home* above); the program is reachable at the
   Tailscale address on the LAN port. Never forward the port to the internet.

Without a desktop there is usually no password store, so keys are kept in the settings file (`~/.config/BMMonitor/`) –
keep the computer to yourself. Updating: `~/bmm/bin/pip install -U <new .whl>` and `systemctl --user restart bmmonitor`
(with the tar package the program's own *Update now*).

  **If a remote device can't connect:** first open the address on the program's computer; check that the Windows
  network profile is *Private*, not *Public*; try the other listed addresses (`ipconfig` in a command prompt shows the
  computer's addresses); make sure the device isn't on a guest network or behind the router's AP isolation.
- **English, Finnish, German (Deutsch), Spanish (Español), French (Français), Italian (Italiano), Swedish (Svenska), Norwegian Bokmål (Norsk), Danish (Dansk) and Icelandic (Íslenska)** – choose the language on the App tab; on first start it follows the
  operating system language (English otherwise). It covers the user interface, the program's own alerts and the
  replies sent to your radio (radio commands: `CMD`, `WHO`, `NOW`, in Finnish also `OHJE`, `KUKA`, `NYT`; `WX`, `RST` and `ECHO` are the same in every language). With accented-letter conversion on, Swedish,
  Norwegian and Danish text to the radio becomes ASCII (å → aa, æ → ae, ø → oe, ä → a, ö → o) and Icelandic þ → th, ð → d. The German,
  Spanish, French, Italian, Swedish, Norwegian, Danish and Icelandic translations are machine-made – corrections are welcome through the feedback function. FMI warnings and Digitraffic
  bulletins stay in Finnish, their source language.
- **Light, dark or automatic theme** (follows the operating system).
- **Automatic updates** – the app checks GitHub for a new version once a day (can be turned off). On Windows
  (installer), macOS and Linux, **Update now** downloads the new version, verifies it against the release's
  `SHA256SUMS.txt`, installs it and restarts the app; the window or browser tab comes back by itself. Test versions (beta) are
  offered when *Install test versions too (beta)* is selected, otherwise only stable releases. *What's new?* in App →
  Version and updates lists the new features and fixes (in test versions beta by beta since the last stable release), and
  the changes in an available update can be read before installing.

Several services use Finnish open data and are most useful in Finland; the BrandMeister features work worldwide.

![Services](docs/screenshot-services.png)

## Download

[Code signing policy](CODE_SIGNING.md) · [Privacy policy](PRIVACY.md)

Get the latest version from **[Releases](https://github.com/hannulma/monitor-for-amateur-radio/releases)**:

| OS | File |
|---|---|
| Windows 10/11 | `MonitorForBrandMeister-<version>-windows-setup.exe` (installer) or `…-windows-portable.zip` |
| macOS 11+ (Intel and Apple Silicon M1–M4) | `MonitorForBrandMeister-<version>-macos-universal.dmg` |
| Linux x86_64 | `MonitorForBrandMeister-<version>-linux-x86_64.tar.gz` |
| Linux arm64 (Raspberry Pi 4/5, 64-bit) | `MonitorForBrandMeister-<version>-linux-arm64.tar.gz` (experimental) |
| Any OS with Python ≥ 3.9 | `pip install monitor_for_brandmeister-<version>-py3-none-any.whl` |

The app runs a small local web server (`http://127.0.0.1:8765/`, nothing is exposed to your network). On Windows
and macOS the user interface opens in **its own window**. Closing the window keeps the app running in the
background – monitoring and alerts continue, and the window comes back from the icon in the notification area
(Windows) or menu bar (macOS). Quit from the icon's menu, **App → Quit**, or Cmd+Q on macOS. You can choose
the browser instead on the **App** tab (*Appearance → User interface*). *Appearance* also has the top-bar clock (local time
and UTC, optionally with seconds). Tabs you don't use can be hidden there too (*Appearance → Visible tabs*); on Linux the app always uses the browser.
Starting the app again while it is running just shows the window or page.

### First launch (unsigned builds)

The builds are not code-signed (signing certificates cost money for a hobby project):

- **Windows:** SmartScreen may say *“Windows protected your PC”* → click **More info → Run anyway**.
- **macOS:** open the `.dmg`, drag the app to *Applications*. On first launch macOS refuses to open it →
  open **System Settings → Privacy & Security** and click **Open Anyway** (or right-click the app → *Open*).
- **Linux:** `tar xzf MonitorForBrandMeister-*.tar.gz && ./monitor-for-brandmeister/monitor-for-brandmeister`.
  On first start the program adds a *Monitor for Amateur Radio* launcher with its icon to the application menu
  (`~/.local/share/applications`), which you can pin to the dock. If you made your own launcher for the program, its
  icon and name are updated. Keep the program file in the same place (the launcher points to it).

### Install with pip

```bash
pip install monitor_for_brandmeister-<version>-py3-none-any.whl   # from Releases
monitor-for-brandmeister            # or: python -m bmmonitor
```

Options: `--port 9000`, `--no-browser` (in window mode: start in the background), `--browser` (browser
instead of the app window), `--demo` (fake traffic, no network), `--diag` (show raw data from
BrandMeister), `-v` (verbose).

## Quick start

On first start a **setup wizard** asks for language and units, what you use the app for (DMR and BrandMeister, APRS
over the internet or with your own radio, in the car or on a tablet, contacts and propagation, monitoring and alerts,
Winlink), your callsign and home location and – for DMR users – the talkgroups to monitor. The visible tabs are
preselected from your uses, and at the end the app lists the settings your setup needs, each with a button that takes
you there. The app suggests the service sources (weather warnings, road traffic, aurora, radiation) by the country of your home
location; you can change them at any time on the *Services* tab, and the wizard never changes a source you chose yourself.
Every step can be skipped, and the wizard can be run again from the ⋯ menu.
The steps below cover the rest.

1. **Talkgroups:** *BrandMeister* tab → *Settings* (at the bottom) → enter talkgroups separated by spaces, e.g. `244* 91 3100`.
   `*` matches any digits, `?` exactly one.
2. **Listen:** click the speaker button next to a talkgroup.
3. **Friends:** *BrandMeister* → *Settings* → *Friends list* → add callsigns or DMR IDs, allow desktop notifications.
4. **Devices:** *BrandMeister* → *Watched repeaters and hotspots* → add your hotspot/repeater by ID or search by callsign.
5. **Alerts on your radio (optional):** *APRS* tab → *Settings* → set an APRS-IS login (your callsign with an
   unused SSID, e.g. `OH2ABC-13`) and the recipient, e.g. `OH2ABC-7`: for a DMR radio the APRS SSID configured in
   BrandMeister SelfCare, for an FM radio with APRS messaging the callsign and SSID set in the radio. Turn on
   *APRS-IS sending* with the switch in the section header, then *Send test message*. BrandMeister delivers the messages to
   DMR radios. FM radios get them through an iGate in range that also passes messages from the network to radio and has heard
   your radio recently, so keep the radio's own APRS beacon on.
6. **Services:** *Services* → set your location (coordinates or Maidenhead locator) and switch on the services you want. Weather warnings can come from the Finnish Meteorological Institute, MeteoAlarm (38 European countries), the US National Weather Service (NWS / NOAA) or Environment Canada (your home location is enough in every country; for some MeteoAlarm countries the app downloads the area boundaries once, about 31 MB), and the aurora alert from FMI magnetometers or the NOAA OVATION forecast (worldwide). Satellite passes lists upcoming passes of the ISS and active amateur radio satellites (CelesTrak orbits, SatNOGS DB frequencies, SGP4) with visible ISS passes and alerts before rise. The *Satellites* tab shows the satellites chosen for alerts on a world map (position, ground track, coverage circle, day/night, next in-range window in the name tag) and a sky plot of the next pass. Base map: Natural Earth (public domain).
7. **APRS radios (optional):** *APRS* tab → *Settings* → *Radios and TNCs* → add Graywolf/Dire Wolf (KISS TCP or AGWPE),
   a KISS TNC on a serial port or a Kenwood/Kantronics TNC.
8. **Log:** *Logs* tab → *Settings* → own callsign and locator; optionally QRZ Logbook, eQSL and HamQTH.

### Commands from your radio

- **DMR radio:** send a private text message to the BrandMeister APRS gateway of your country (*country code + 999*, e.g.
  **244999** in Finland) in the form `<app APRS login> <command>`, e.g. `OH2ABC-13 TG244`.
- **FM radio with APRS messaging:** send an APRS message directly to the app's APRS login (e.g. `OH2ABC-13`) with just the
  command, e.g. `TG244`.

| Command | Answer |
|---|---|
| `CMD` (`OHJE`) | list of commands |
| `TG244` | who is talking now / talked last, when and how long |
| `WHO OH2ABC` (`KUKA`) | when and where the station was last heard |
| `NOW` (`NYT`) | active transmissions in your monitored talkgroups |
| `WX` | weather at your home location (Open-Meteo), e.g. `WX KP20: -2,1C SW 4(9)m/s RH87% 1012hPa snow` |
| `RST` or `RST OH2ABC` | signal report from BrandMeister data: last transmission, device, talkgroup and time, plus RSSI (dBm and S-units) and BER when the repeater or hotspot reports them |
| `ECHO text` | sends the text back, for testing the link |
| `WL` / `WL FETCH` | Winlink (Pat): number of unread messages and the last fetch / fetch with Pat's default connection. Own callsign only (any SSID), because a fetch transmits on the radio; the reply never shows senders or subjects |
| feed command, e.g. `SAA` | latest item of that feed |

`WX`, `RST` and `ECHO` work the same in every language. If a feed uses the same command word, the feed wins (the settings
show a warning). The `WX` reply goes through the public APRS-IS, so it only shows your 4-character locator, and the
weather is fetched for your location rounded to 0.1°.

Only your own callsign and the configured recipients may send commands by default.

## Privacy

Everything runs on your own computer. Settings, logs and statistics are stored locally:

- Windows: `%APPDATA%\BMMonitor\`
- macOS: `~/Library/Application Support/BMMonitor/`
- Linux: `~/.config/BMMonitor/`

Your optional BrandMeister API key and own APRS-IS passcode are kept in the operating system's keychain (Windows Credential Manager, macOS Keychain); where none is available, in `config.json` in that folder.

No telemetry or analytics. The [privacy policy](PRIVACY.md) lists every service the program contacts when you enable
the corresponding feature, and how to switch each one off.

## Code signing policy

The Windows builds are being prepared for free code signing by the SignPath Foundation (application pending; until
then the builds are unsigned). Signed releases will read: *Free code signing provided by
[SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).*
Team roles, what is signed and how: [CODE_SIGNING.md](CODE_SIGNING.md).

## Data sources and APIs

BrandMeister Last Heard (socket.io) and Halligan API v2, BrandMeister Hoseline audio, APRS-IS, FMI open data,
NOAA SWPC, STUK (via FMI open data), Fintraffic Digitraffic (roads and marine AIS), aisstream.io, adsb.fi, adsb.lol. See [docs/TECHNICAL.md](docs/TECHNICAL.md) for
endpoints, protocols and implementation notes.

Please be considerate with public services: the app uses conservative polling intervals and the same public
interfaces as the official web pages.

## Development

```bash
git clone https://github.com/hannulma/monitor-for-amateur-radio
cd monitor-for-amateur-radio
pip install -e ".[test]"
pytest
python -m bmmonitor --demo        # UI with fake traffic
```

**Releasing:** bump `__version__` in `bmmonitor/__init__.py` and push to `main`. When the version has not been
released yet, GitHub Actions builds the Windows installer, macOS disk
image (universal2: Intel and Apple Silicon), the Linux binary and the Python package, creates the tag `v<version>` and publishes a release
(versions like `0.9.0b1` are marked as pre-releases). Installed apps pick the new version up through the
built-in update check.

## Disclaimer

This is an independent hobby project and is **not affiliated with, endorsed by or supported by the
BrandMeister team**. BrandMeister is the name of its respective owners. Use the network and its interfaces
according to the [BrandMeister policies](https://wiki.brandmeister.network/index.php/Policies_and_Rules) and
your amateur radio licence.

## License

[MIT](LICENSE) © 2026 OH2BEA

The installation packages include, as a separate program, [Dire Wolf](https://github.com/wb2osz/direwolf) (© John
Langner WB2OSZ, GPL-2.0) and the libraries it uses: [Hamlib](https://github.com/Hamlib/Hamlib) (LGPL-2.1) and on macOS
PortAudio (MIT) and hidapi (BSD). Their licences and the exact source version are in the package's direwolf folder
(LICENSE-direwolf.txt, SOURCES.txt); the build recipe is tools/build_direwolf.sh.

For SDR dongles the packages also include, as separate programs, rtl_test, rtl_fm and rtl_sdr from
[rtl-sdr](https://github.com/osmocom/rtl-sdr) (GPL-2.0-or-later, with [libusb](https://github.com/libusb/libusb), LGPL-2.1) and
[dump1090](https://github.com/flightaware/dump1090) (FlightAware's version, GPL-2.0-or-later; on Windows with the MSYS2 runtime,
LGPL-3.0) and [dumpvdl2](https://github.com/szpajder/dumpvdl2) (GPL-3.0-or-later, with
[libacars](https://github.com/szpajder/libacars), MIT, and [zlib](https://github.com/madler/zlib), zlib licence) and [acarsdec](https://github.com/f00b4r0/acarsdec) (© Thierry Leconte, Thibaut Varène and others, GPL-2.0, with [cJSON](https://github.com/DaveGamble/cJSON), MIT). *hfdec* for HF listening is this app's own helper (MIT, tools/hfdec) and includes
[ft8_lib](https://github.com/kgoba/ft8_lib) (© Kārlis Goba YL3JG, MIT), KISS FFT (BSD) and [miniaudio](https://github.com/mackron/miniaudio) (public domain / MIT-0). Ship AIS messages are decoded by [AIS-catcher](https://github.com/jvde-github/AIS-catcher) (© jvde-github and others, GPL-3.0), built without its web server,
databases and device drivers. *airspyrx* for Airspy receivers is also this app's own helper (MIT, tools/airspyrx) and uses
[libairspy](https://github.com/airspy/airspyone_host) (© Airspy, Benjamin Vernoux, Youssef Touil and others, BSD). Their licences, exact source versions and our small changes are in the package's sdr folder (SOURCES.txt); the build
recipe is tools/build_sdr.sh.

The APRS symbol graphics are the aprs.fi symbol set by Heikki Hannikainen, OH7LZB ([hessu/aprs-symbols](https://github.com/hessu/aprs-symbols/)),
which its author has made free for any APRS application; sources and licences of individual symbols are in
bmmonitor/static/aprs-symbols/COPYRIGHT.md. The English symbol names are based on
[hessu/aprs-symbol-index](https://github.com/hessu/aprs-symbol-index) (CC BY-SA 4.0).

APRS devices and programs are identified with the list [aprsorg/aprs-deviceid](https://github.com/aprsorg/aprs-deviceid)
(Hessu, OH7LZB, and contributors, CC BY-SA 2.0). The converted file bmmonitor/static/aprs-devices.json is under the same licence.

The offline map is drawn with [MapLibre GL JS](https://maplibre.org) (BSD-3-Clause) through
[maplibre-gl-leaflet](https://github.com/maplibre/maplibre-gl-leaflet) (ISC); map styles come from
[@protomaps/basemaps](https://github.com/protomaps/basemaps) (BSD-3-Clause), fonts are Noto Sans (SIL OFL 1.1) and icons
from tangrams/icons (MIT). Licenses are in bmmonitor/static/vendor/maplibre. Map data © OpenStreetMap contributors
(ODbL), basemap [Protomaps](https://protomaps.com).

Aircraft messages are interpreted by [@airframes/acars-decoder](https://github.com/airframesio/acars-decoder-typescript) (MIT);
airport names are from [OurAirports](https://ourairports.com/data/) (public domain) and airline names from
[Virtual Radar Server standing data](https://github.com/vradarserver/standing-data) (CC0). Licenses are in bmmonitor/static/vendor/acars.

The DXCC entity list (bmmonitor/static/dxcc.json) is converted from [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json)
(Apache-2.0); the licence is in bmmonitor/static/dxcc.LICENSE.txt.
