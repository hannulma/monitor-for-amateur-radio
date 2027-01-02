# Technical notes

Implementation notes for developers. The app is a Python asyncio application (`aiohttp` web server + a
`python-socketio` client) with a single-page UI in `bmmonitor/static/`.

| Module | Purpose |
|---|---|
| `bmmonitor/app.py` | web server, BrandMeister Last Heard client, talkgroup state, REST/WebSocket API, startup |
| `bmmonitor/messaging.py` | APRS-IS client (messages, acks, retries), feeds, message log |
| `bmmonitor/features.py` | heard-station index, friend alerts, device monitor, statistics, radio commands |
| `bmmonitor/services.py` | open-data services (lightning, warnings, space weather, aurora, radiation, traffic) |
| `bmmonitor/bmapi.py` | BrandMeister Halligan API v2 client |
| `bmmonitor/static/index.html` | user interface: markup, splash and boot scripts |
| `bmmonitor/static/app.css` | user interface styles |
| `bmmonitor/static/js/NN-*.js` | main script in parts (served as one `/static/app.js`, see `bmmonitor/webui.py`) |
| `bmmonitor/static/player.js` | Hoseline audio player (MessagePack + G.711 μ-law) |
| `bmmonitor/webpush.py` | Web Push: VAPID (RFC 8292), aes128gcm payload encryption (RFC 8291), subscriptions (`push_subs.json`), sending the same alerts as desktop notifications |
| `bmmonitor/quiet.py` | quiet hours: `is_quiet`, `AlertLog` (marks alerts), `QuietHours` (summary when the period ends) |
| `bmmonitor/static/sw.js` | Service worker (push → notification, click opens the tab); no caching |

## BrandMeister

**Last Heard** – socket.io at `https://api.brandmeister.network`, path `/lh`, event `mqtt`; no API key.
- After connecting the client must `emit("join", "everything")` – otherwise nothing is sent. Narrower rooms
  exist: `dst_<tg>`, `src_<id>`, `con_<id>`.
- `emit("searchHouse", {"query": null, "amount": 500})` returns roughly the last 500 events (about 3–4 minutes
  of the whole network) as `mqtt` messages with `topic: "LH-Startup"`, followed by `searchHouseComplete`.
  `Start`/`Stop` are strings in history rows.
- `emit("lastUserList", {"talkgroups": [tg]})` → `userHistoryQuery`: users heard in a talkgroup with
  call counts and last-heard time.
- One call produces several sessions (one per device/link), and short key-ups often arrive as a bare
  `Session-Stop` without `Session-Start`; friend alerts therefore identify a call by source ID + start time.
- Data/SMS sessions appear only as metadata (sender, recipient, time, route); message text is not published.

**Halligan API v2** – `https://api.brandmeister.network/v2/`
- Public: `talkgroup`, `registry/byCall/{call}`, `registry/{id}`, `device/byCall?callsign=`, `device/{id}`,
  `device/{id}/profile` (static, dynamic, timed and blocked subscriptions). `last_seen` is UTC.
- With `Authorization: Bearer <key>` (own devices only): `POST /device/{id}/talkgroup {slot, group}`,
  `DELETE /device/{id}/talkgroup/{slot}/{group}`, `GET /device/{id}/action/dropDynamicGroups/{slot}`,
  `…/dropCallRoute/{slot}`, `…/removeContext`. Simplex hotspots use slot 0.
- Requests with a custom `User-Agent` containing the app name returned HTTP 403, so the default client UA is used.

**Log phase 2** (`bmmonitor/qsl.py`) – ADIF parser (field length in characters, falling back to UTF-8 bytes when a
character count would run into the next tag, as this program's own export writes byte lengths). Import:
duplicates = same base callsign, same band (if both known) and start within ±15 min; unknown modes, bands and
PROP_MODE values are kept as given; imported rows get no upload status (not sent automatically). Confirmations are
stored in `qsl_qrz`, `qsl_eqsl`, `qsl_lotw` (date YYYYMMDD or "Y") and matched with ±30 min. QRZ: `ACTION=FETCH`,
`OPTION=MAX:250,AFTERLOGID:n[,STATUS:CONFIRMED]` paged by the highest `app_qrzlog_logid`; confirmed =
`app_qrzlog_status=C`. eQSL: `DownloadInBox.cfm?ConfirmedOnly=1[&RcvdSince=YYYYMMDDHHMM]`, then the linked `.adi` (only
followed on eqsl.cc over HTTPS). LoTW: `lotwreport.adi?qso_query=1&qso_qsl=yes&qso_qslsince=…`; a reply without
`<eoh>` is an error page; `APP_LoTW_LASTQSL` is stored as the next start date. Cursors and last-check times live in the
`meta` table of `qso_log.sqlite`; automatic fetch every 12 h (`qsl_auto`). The LoTW password is in the keyring
(`lotw-password`).

**Repeater map** (`bmmonitor/rptmap.py`) – every voice session on a monitored talkgroup is stored with its
`ContextID` (the repeater or hotspot). Missing device locations are fetched one at a time (1.5 s apart) from
`/v2/device/{id}` (`lat`, `lng`, `callsign`, `city`) – only while a browser reports the map visible
(`GET /api/rptmap/seen`, valid 3 min) – and cached in `rptmap_devices.json` for 30 days (devices without a location
or 404: 7 days). Hotspots (9-digit IDs) are rounded to 0.1°. The speaker's country comes from the MCC prefix of the DMR
ID. The map area is derived from the talkgroup patterns: first three digits = ITU E.212 MCC (UK 234/235, USA 310–316),
TG 91–97 = world/continents; unknown patterns fall back to the extent of the traffic. Base map:
`static/countries.json`, Natural Earth 1:50m admin-0 countries simplified with `tools/make_countries.py`
(ISO alpha-2 code, rings and a view box of the mainland and nearby areas).

**Hoseline audio** – `wss://hose.brandmeister.network/spotter/?token=test:test`, sub-protocol `spotter`
(the same public interface as the Hoseline web page). Messages are MessagePack arrays:
- client → server: `[1, [tg, …]]` join, `[2, [tg, …]]` leave, `[3]` reset
- server → client: `[11, _, srcId, tg, _]` call start, `[13]` call end, `[20, <960 bytes>]` audio
  (G.711 μ-law, 8 kHz, 120 ms), `[21, "alias"]` talker alias, `[22, dB]` level.
Talkgroups 1–90 are not supported by Hoseline. Devices on the local network connect through the app (`/ws/hose`, a byte-for-byte relay to Hoseline, max 8 listeners) because some browsers (iPad Safari) cannot open the Hoseline connection directly; the working route is remembered per browser, and if a route does not open in 6 s the other one is tried.

## APRS

- APRS-IS login `user CALL-SSID pass <passcode> vers … filter g/BASE*/… b/BASE*/…` – group filter for
  messages addressed to any SSID of the watched callsigns and budlist filter for messages sent by them.
- Messages are sent as `CALL>APZBMM,TCPIP*::ADDRESSEE:text{id}`; up to 3 tries 45 s apart until an `ack`.
  Optional *no-ack* mode sends once without a message ID.
- The app acknowledges only messages addressed to its own login; messages to other SSIDs (e.g. a radio or
  another APRS client) are acknowledged by that station / the BrandMeister gateway.
- BrandMeister APRS gateway: APRS messages to the callsign-SSID configured for a DMR ID in SelfCare are
  delivered as DMR SMS; from the radio, send a private message to the national gateway ID (*country code + 999*,
  e.g. 244999) as `<RECIPIENT> <text>`.
- FM radios with APRS messaging: messages reach the radio through a two-way iGate that has heard it recently; commands are
  sent as an APRS message straight to the app's own login with just the command as text (no gateway ID).

### Ships (AIS)

`bmmonitor/adsb.py` (Aircraft, ADS-B) runs only while the *Aircraft (ADS-B)* map layer is on and a home location is set.
Sources: `opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{NM}` and `api.adsb.lol/v2/…` (ADSBexchange v2 format, radius
≤ 250 NM, centre rounded to 0.1°, every 15 s; adsb.fi terms: 1 req/s, personal non-commercial use, attribution and link
shown in the map), a Radarcape (`http://<device>/aircraftlist.json`) or your own dump1090-fa/readsb/tar1090
(`…/data/aircraft.json`) on the LAN every 5 s; the parser accepts both `ac`/`aircraft` lists and Radarcape's short keys
(`fli`, `spd`, `trk`, `vrt`, `squ`, `typ`, `reg`). The radius (25/50/100/200/450 km) is applied locally; positions older
than 120 s are dropped. `GET /api/adsb` returns the filtered list (altitude filter `all`/`lt3000`/`lt1000`/`gt6000`,
hide ground; emergencies always shown). Alerts (`kind: palvelu`, `service: adsb`, level `bad`) for squawk 7700/7500
(`alert`) and 7600 (`alert_7600`), once per aircraft and code per hour; optionally to radio. Icons follow `kind` (`aircraft_kind`: ADS-B emitter category A1–A7/B1/B4 first, then ICAO type lists for wide-body,
turboprop, helicopter and light aircraft); category C* (ground vehicles, obstacles such as `TWR`) is dropped. The map
label always shows the flight level (`FLxxx`, `GND`); the card uses the user's units. The receiver address is
an address field that LAN devices cannot change. The page updates markers in place, so an open card stays open.

`bmmonitor/ais.py` runs only while the *Ships (AIS)* map layer is on and a home location is set.

- **Digitraffic** (default): `https://meri.digitraffic.fi/api/ais/v1/locations?latitude&longitude&radius` (GeoJSON,
  radius in km, centre rounded to 0.1°) once a minute, and `/api/ais/v1/vessels` (names, call signs, types,
  dimensions, draught in 1/10 m) every 6 hours. Requests carry `Digitraffic-User: MonitorForAmateurRadio/<version>`
  and `Accept-Encoding: gzip`. Data © Fintraffic, licence CC 4.0 BY – shown in the map attribution.
- **aisstream.io**: websocket `wss://stream.aisstream.io/v0/stream`, subscription (API key, bounding box of the
  radius, `PositionReport`/`StandardClassBPositionReport`/`ShipStaticData`) sent within 3 s of connecting. The
  key stays in the backend (keyring `aisstream-api-key`).
- Ships older than one hour are dropped. Type groups follow the AIS ship type: cargo 70–79, tanker 80–89,
  passenger 60–69 and 40–49, fishing 30, pleasure 36–37, special 31–35 and 50–59, other the rest;
  *hide moored/anchored* hides navigational status 1 and 5. The browser polls `GET /api/ais` every 30 s.

### Propagation (Radiosää)

`bmmonitor/propagation.py` and `bmmonitor/tropo.py` run only while the tab's switch is on.

- **PSK Reporter**: MQTT 3.1.1 over TLS to `mqtt.pskreporter.info:1884` (own minimal client, QoS 0, keepalive 60 s,
  reconnect 5 s → 2 min). Topics `pskr/filter/v2/+/+/{CALL}/#` (own callsign as sender), `…/+/+/+/+/{GRID}/#` and
  `…/+/+/+/+/+/{GRID}/#` (own 4-character square as sender / receiver). Client ID `MonitorForAmateurRadio-<version>-<call>-<n>`.
  Spots kept in memory for 6 h; `/api/prop?mins=&bands=&modes=` returns the latest point per (kind, band, far station)
  and a per-band summary (count, farthest, 8 direction sectors).
- **RBN**: `telnet.reversebeacon.net:7000` (CW/RTTY), login with the own callsign, lines `DX de SKIMMER-#: kHz DX MODE
  dB WPM … HHMMZ`. Own callsign spots and spots by skimmers in the own country are kept; positions from the callsign
  prefix (`bmmonitor/prefixes.py`, call areas for W/VE/JA/UA/VK).
- **Tropo estimate**: Open-Meteo, 7 × 7 grid (1.5° × 3°) around home, hourly 2 m values, surface pressure and
  1000/925/850 hPa temperature, humidity and geopotential height, 3 days, every 3 h. N = 77.6 P/T + 3.73·10⁵ e/T²;
  the steepest dN/dh between the surface and pressure levels above ground gives 0 normal (> −60 N/km), 1 enhanced,
  2 strong (< −90), 3 ducting likely (< −157). Coarse levels smooth out thin inversions – an approximate indicator only.
- **Aurora oval**: NOAA SWPC `ovation_aurora_latest.json` every 10 min, max per 2° cell (≥ 3 %).
- **APRS tropo meter**: farthest directly heard position in the last hour vs. the median of daily maxima over 14 days.

### HF tab (0.53)
`bmmonitor/dxcluster.py`: one telnet connection (`Cluster.once`), login with the callsign, `sh/dx/30` once after the greeting, nothing else
is sent. `parse_spot` reads real-time and `sh/dx` lines; `mode_of` takes the mode from the comment, otherwise from the FT8/FT4 frequencies or
the band plan; `split_khz` reads UP / DN / QSX. Reconnect 30 s → 15 min; a refusal (password, callsign already connected) waits 15 min.
`bmmonitor/hfspots.py` (`mon.hf`, config `hf`): one row = callsign + band + class (PH, CW, DG), kept 60 min, with up to 40 listeners.
Sources: cluster (`dx`), RBN lines from the Propagation connection (`rbn`; the cluster's own skimmer spots only when that is off), PSK
Reporter and WSJT-X reports heard in the own grid (`pskr`, `wsjtx`), activations (`pota`, `wwff`; a self-spot is not a listener). "Near" =
some listener within `near_km`. `Needs` is built from the log when `QsoLog.rev` changes (direct contacts only). `GET /api/hf?mins=&cls=&bands=
&near=&need=&q=`, `POST /api/hf/spot {khz, call, comment}` (button only, 15 s apart). Tuning: `POST /api/rig/set {id, op: "spot", v: {hz, m, tx}}`
(`RigDesk._spot`, `rig_mode`): split on with `S 1 VFOB` / `I`, or off if the radio reports it on. UI `static/js/20-hf.js`.

### PSK Reporter reports (Lokit)

`bmmonitor/pskr.py`, only while `log.pskr` is on. IPFIX over UDP to `report.pskreporter.info:4739` (test mode: port
14739 and the 0x80 test bit) as in pskreporter.info/pskdev.html: receiver options template 0x9992 (receiverCallsign,
receiverLocator, decodingSoftware) in every packet; sender templates 0x9993 (senderCallsign, frequency 4 bytes, mode,
informationSource 1 byte, senderLocator, flowStartSeconds) and 0x9994 (same without locator); descriptors in the first
three packets and then hourly; observation domain random and kept in the log database. `informationSource = 2` (from a
call log). A contact is queued when added (status column `pskr`: queued / sent / test / skip-inet / skip-nofreq /
skip-old); skipped: `PROP_MODE` INTERNET/RPT/ECH, no frequency, older than 24 h; ADIF imports are never queued. The
queue is sent about every 5 minutes (randomised), the same callsign at most once an hour. *Heard me*: `/api/log` marks
rows from the last 8 h when the Propagation feed holds a PSK Reporter/RBN spot of the own callsign received by the
contact's station on the same band within ±30 min of the contact.

### Activations (Aktivoinnit)

`bmmonitor/activations.py` runs only while the tab's switch is on.

- **Sources**: POTA `api.pota.app/spot/activator` and WWFF `spots.wwff.co/static/spots.json` every 60 s; planned POTA
  activations `api.pota.app/activation` and WWFF `spots.wwff.co/static/agendas.json` every 30 min (WWFF country from the
  program code: `OHFF` → prefix `OH` → `prefixes.call_latlon` → `countries.json`) (kept if they start within 48 h and last ≤ 3 days). Spots older than
  1 h are dropped and duplicates merged by (program, callsign, reference). User agent `MonitorForAmateurRadio/<version>`.
- **Country**: point-in-polygon on `static/countries.json` (simplified Natural Earth outlines), with a nearest-vertex
  fallback within 0.5° for coastal points. The home country comes from the home location.
- **Filters**: area `country` (same country code; if home is not in any country, 500 km), `500`, `1500`, `km`
  (`area_km`, 5–5000; great-circle distance) or `world`; spots and planned activations carry `km` and `brg` (initial
  bearing from home); programs; bands from the frequency; mode groups FM/SSB/CW/DATA/OTHER. Friends always pass.
- **Alerts**: the first fetch after start or a settings change only seeds; afterwards each (program, call, reference)
  alerts at most once per 12 h, planned ones once a day ahead. Alert keys persist in `activations_state.json` (14 days).
- **Log**: `POST /api/activations/ref {call, band}` returns the latest matching spot within 2 h. QSO fields `pota_ref`,
  `wwff_ref`, `sota_ref`, `contest_id` → ADIF `POTA_REF`, `WWFF_REF`, `SOTA_REF`, `CONTEST_ID`. JOTA-JOTI = third
  weekend of October, Friday 00:00 – Sunday 24:00 local time; contacts then get `CONTEST_ID=JOTA` unless set.
- **Reference locations**: spot coordinates are learned into `activations_refs.json` (`"prog|REF" → [lat, lon, ts]`,
  60 days); planned POTA references missing from it are looked up at `api.pota.app/park/<ref>` (≤ 25 per planned round,
  0.3 s apart; "not found" is cached too). WWFF has no per-reference lookup (the directory CSV is ~25 MB), so planned
  WWFF references without a learned location fall back to the home-country rule.
- **Activators on APRS**: `aprs_watch` = visible running activations plus visible planned ones starting within 12 h
  (≤ 40 base calls). `is_filter()` adds `b/CALL*/…` to the APRS-IS filter; `AprsClient` sends `#filter …` on the open
  connection when it changes (at most once a minute). Positions come from `aprsrx.handle_frame` (RF) and
  `AprsClient._act_line` (APRS-IS, third-party unwrapped) via `handle_aprs`; kept 6 h; snapshot `act.aprs`. Arrival
  alert (`alert_arrive`) when within 2 km of the reference point, once per 12 h per (call, reference).
- **POTA self-spot** (`POST /api/activations/selfspot {ref, mhz, mode, comment}`; view-only mode rejects it): body as
  pota.app's Add Spot form, `POST https://api.pota.app/spot` JSON `{activator, spotter, frequency (kHz string), reference,
  mode, source: "Monitor for Amateur Radio", comments}`, activator = spotter = the log's own base callsign. The reference
  is checked first at `api.pota.app/park/<ref>` (`GET /api/activations/park?ref=` for the form); at most one spot per
  60 s; one attempt only, errors are shown to the user (POTA asked for graceful failure); the spot list is refreshed
  right after. In demo mode nothing is sent.
- **WWFF self-spot** (`{prog: "wwff", ref, mhz, mode, comment, test}`): `POST https://spots.wwff.co/api/spots/add` with
  header `X-API-Key` and JSON `{activator, spotter, frequency_khz (number), reference, mode, remarks[, dryrun]}`; the
  test checkbox sends `dryrun: true` (validated, not published, does not use the 60 s limit). The reference is checked
  first with `GET /api/references/validate?reference=` (name, latitude/longitude; also used for planned WWFF references,
  at most 25 per round). 401 = key rejected, 409 = duplicate; one attempt only. User agent
  `MonitorForAmateurRadio/<version> (+repo URL)`.
- **WWFF planned activation** (`{kind: "agenda", ref, start, end (ISO 8601 with offset), band, mode, comment, pin, test}`):
  `POST /api/agendas/add` with `{activator_call, reference, utc_start, utc_end (UTC, Z), pin (4–12), poster, band, mode,
  remarks[, dryrun]}`; start in the future (≤ 1 year), length ≤ 7 days; same 60 s limit; on success the planned list is
  fetched again. The API has no edit/delete – the WWFF website with the PIN.
- **APRS message counter**: `POST /api/aprs/preview {text}` returns the cleaned text length and `split_info()` parts
  (`SEND_PARTS` = 3) and whether the end would be cut; the page refuses to send a message that would be cut.
- **Built-in Direwolf** (`bmmonitor/direwolf.py`, radio type `dw_audio`): `tools/build_direwolf.sh` builds Dire Wolf
  (pinned commit, 1.8.2) with a static Hamlib (and on macOS static universal PortAudio and hidapi; Windows in MSYS2 UCRT64,
  fully static) in every PyInstaller job; the folder `direwolf/` (binary, tocalls.yaml, symbols, GPL licence, SOURCES.txt)
  is added as data. `DirewolfLink` writes `direwolf.conf` (ADEVICE, MODEM 1200/300, PTT RIG 2 host:port via the radio's
  rigctld / serial RTS/DTR / CM108 / none, TXDELAY, `AGWPORT 0`, `KISSPORT 0` + a free 127.0.0.1 port), starts Direwolf
  with `-t 0 -a 30`, parses its output (audio level, KISS ready, errors) and connects with KISS TCP. Sound cards: Linux
  `/proc/asound/cards` (plughw:CARD=…,DEV=0), Windows/macOS by starting Direwolf briefly and parsing its device list
  (`GET /api/aprsrx/audiodevices`, local only). The dw settings are address-like (`lan.ADDRESS_LISTS`): remote devices
  cannot change them. macOS: `NSMicrophoneUsageDescription` in Info.plist.
- **Callsigns on the map (0.57.0)**: `aprsrx.IS_CALL` accepts up to 9 characters with the SSID (APRS-IS rule), also a lower-case SSID; such stations reach RF
  only inside a third-party packet. The iGate still uses the AX.25 form and `hamcall.check`, so they are shown but never gated. `/api/aprsrx/extra?layer=is`
  returns stations and objects (`obj: true`). `_pos_body()` also finds a position that starts with `!` within the first 40 characters.
- **Own station** (`bmmonitor/station.py`): `aprsrx.beacon` (enabled, call, symbol, comment ≤ 40, interval 10–240 min,
  path, route rf/is/both, precision → APRS position ambiguity 0/2/3/4) sends `=DDMM.mmN/DDDMM.mmE<sym>comment` with
  tocall APZBMM via `aprsrx.transmit` and/or `CALL>APZBMM,TCPIP*:` on APRS-IS; `POST /api/station/beacon` sends now.
  `aprsrx.igate.enabled`: every RF frame goes through `Station.gate`, which first drops sources that are not amateur
  callsigns (`hamcall.check`: shape prefix+digit+suffix ≤ 6, SSID 0–15, ITU-allocated prefix – no Q*, 0*, 1*, unallocated
  letter+digit blocks –, N0CALL/NOCALL/MYCALL; counted in `rejected` / `rejected_calls`) → `gate_line` (`SRC>DEST,PATH,qAR,LOGIN:info`, qAO when IS→RF is off or no radio can transmit;
  skipped: NOGATE/RFONLY/TCPIP/TCPXX in path, `?` queries, own login; a `}` third-party packet is unwrapped and its inner
  packet gated unless its header has TCPIP/TCPXX). Since 0.39 (aprsc `doc/IGATE-HINTS.md`, aprs-is.net IGateDetails) the
  info is forwarded as raw bytes up to the first CR/LF (no charset conversion, NUL and trailing spaces kept), duplicates
  are not filtered (the APRS-IS servers do it) and queue items older than 10 s (`GATE_MAX_AGE`) are dropped instead of
  being sent late after an outage. The line is written to the APRS-IS socket at once (queue item `gate`, no 2 s
  spacing); only with a verified passcode. IS→RF uses the raw line bytes (`is_rf_packet(..., raw)`), so the message text
  goes to RF unchanged. A third-party packet heard on RF with TCPIP/TCPXX in its inner header marks the inner
  source as an APRS-IS station (`note_rf_third_party`). TNC-2 init sends `PASSALL OFF`.
  IS→RF (0.31, `igate.is_rf`): `Station.is_filter()` adds `g/` and `b/` for up to 30 RF-heard amateur calls
  (`last_heard` = direct, `heard_src` with `heard_via: digi`) to the APRS-IS filter (`#filter` at most once a minute).
  `AprsClient._handle_line` passes `::` lines to `Station.gate_is`: sender and addressee pass `hamcall.check` and the
  block/allow lists, addressee heard within `heard_min`, not seen on APRS-IS itself (TCPIP*/TCPXX*, qAC/qAX/qAU within 1 h, `note_is_line`, or gated to RF by
  another iGate), sender not heard on RF itself within `heard_min` (`heard_src`), no TCPXX/NOGATE/RFONLY in the sender's header, same (src, addressee, text) not heard on RF (`note_rf_message`, also third-party copies) – checked again
  after a 3 s delay; limit `max_per_min` total and 3/min per addressee. Sent with `aprsrx.transmit(login, TOCALL,
  rf_path, b"}SRC>DEST,TCPIP,LOGIN*::ADDRESSEE:text")`; `is_rf_log` keeps the last 20.
  Sender position (0.31.0b2, `igate.sender_pos`, default on): `note_is_line` caches each station's own position packets
  (`!=/@` and Mic-E, not NOGATE/RFONLY) from APRS-IS; after a gated message the sender's position is sent once if under
  1 h old, otherwise the sender is added to the `b/` filter (`pos_want`, 30 min) and its next position is sent; at most
  once per 30 min per sender (`pos_sent`), counted in `max_per_min`; format `}SRC>DEST,TCPIP,LOGIN*:<position>`.
- **Status message** (`station.py`): `aprsrx.beacon.status` off/text/freq, `status_text` template (`{freq}` → `144.800MHz`,
  `{mode}`, `{call}`; ≤ 62 chars), `status_interval` 10/15/30/60/120 min. Sent as `>text` with the beacon's call, route
  and path (`Station._send`); `freq` uses `aprsrx.rig_state` (tx radio first) and is skipped without a reading. When the
  text changes (frequency change) a new status goes out `STATUS_CHANGE_GAP` = 120 s after the previous one at the earliest.
  `POST /api/station/beacon {"what": "status"}` sends now.
- **Own AIS receiver**: radio type `dw_audio` with `dw.modem = "ais"` writes `ARATE 48000` + `MODEM AIS` (no PTT, `tx`
  forced off). Direwolf delivers each AIS sentence as `AIS>APDWxx,NOGATE:{DA!AIVDM,…`; `AprsRx._on_frame` routes these to
  `AisFeed.feed_nmea` (not stored as APRS packets). `bmmonitor/aisdec.py` reassembles multi-part sentences and decodes
  types 1–3, 5, 12, 14, 18, 19, 24, 27. Own-receiver ships live in `AisFeed.rf_ships` (pruned after 1 h) and are merged
  with the internet source in `ship_list()` (newer position wins, `rf: true`); `ais.source = "none"` = own receiver only.
  Safety texts (types 12/14) are kept in `rf_texts` (50).
- **Unread markers**: `secOpen(key)` is true only when the section's tab is open and the section (and any parent
  section) is unfolded; APRS messages (`aprs-msgs`), Winlink mail (`wl-mail`), alerts (`valv-alerts`) and activations
  (`act-list`) are marked seen only then. `secNew(key, n)` shows "N new" in a collapsed section's heading; the tab badge
  stays visible on its own tab while the section is collapsed. Opening a section re-evaluates the badges.
- **Tab bar menu** (`#tabMenu`, ⋯): expand/collapse all sections and a shortcut to App → Appearance; a dot on the button
  when tabs are hidden. The Devices tab was removed in 0.51.0b2: monitored
  repeaters and hotspots (`bm-devices`) and friends' status (`bm-friends`, only when the list has calls) are on the BrandMeister tab, the
  friends list is the settings group `cfg-friends`, and gateway monitoring (`dev-wlgw`) is on the Winlink tab with `wlGwMark()` setting the
  heading state and the tab mark. `Monitor._move_tabs()` runs once (`devices_moved`): a hidden target tab becomes visible if the Devices tab
  was visible and had content. `GONE_TABS` are accepted in old backups and dropped. `TAB_MOVED` maps old links; the hash `#tab:section` and
  push data `{tab, go}` open a section.
- **Monitoring tab** (`data-tab="valvonta"`): ships and aircraft lists from `/api/ais` and `/api/adsb` every 15 s while
  the tab is open; the switches set `ais.enabled` / `adsb.enabled` (same as the APRS map layers). The alert log moved
  here.
- **APRS symbols** (`bmmonitor/static/aprs-symbols/`): sprites from hessu/aprs-symbols (24 px @2x = 48 px cells, 16 × 6,
  chars 33–126; `symbols-0` primary `/`, `symbols-1` alternate `\`, `symbols-2` overlay characters) and `symbols.json`
  (names in en/fi/de/es/fr/it, generated by `tools/make_aprs_symbols.py`). `symHtml(code, px)` draws a symbol as CSS
  background; an overlay code (`R&`) = alternate-table symbol `\&` + overlay char drawn on top. The beacon symbol is
  composed from the picked base symbol and the optional overlay (`symFieldValue`). APRS map markers use the station's
  `sym` unless the per-device setting `bmm.covSym` = 0.
- **APRS settings UI**: five groups (`aprs-g-conn`, `aprs-station`, `aprs-g-msg`, `aprs-g-map`, `aprs-g-alerts`); each
  `.gsub[data-autosave]` names the existing save handler(s) it triggers on `change` (debounced; radio rows 1.2 s), and the
  result is shown in the group heading. The beacon path select is also saved as `messaging.rf_path` (one transmit path).
- **Direwolf extras**: per-packet audio level ("audio level = N"; the periodic `-a` average is not shown), last 10 kept;
  `direwolf.pid` + command-line check kills our own stale Direwolf before a start, and on Linux `PR_SET_PDEATHSIG`
  stops it if the app dies. Levels: `bmmonitor/mixer.py` (`amixer -c CARD scontents/sset NAME capture|playback N%`;
  `GET/POST /api/aprsrx/mixer`, local only), Windows/macOS open the system sound settings; `POST /api/aprsrx/txtest`
  sends `>Monitor for Amateur Radio TX test` without a path (≤ 1 / 10 s).
- **KISS server** (`bmmonitor/kissserver.py`, `aprsrx.kiss_server` {enabled, port 8002, lan, rx_only}): asyncio server on
  127.0.0.1 (0.0.0.0 with lan); `AprsRx._on_frame` and `AprsRx.transmit` feed every frame to the clients; client data
  frames go to `tx_link()` through a token bucket (2 s, burst 3) and are echoed to the other clients. Max 8 clients; a
  client with > 256 kB unsent is skipped. Settings are address-like for remote devices.
- **Trails**: `/api/adsb?trail=`, `/api/ais?trail=`, `/api/aprsrx/stations?trail=` (5/15/30/60/180/360 min). ADS-B and
  AIS keep per-object history in memory (≤ 6 h, 720 points); APRS stations from the packet database. Aircraft heading
  falls back to true/mag/nav heading and then the last known track. Smooth movement is client-side: position predicted
  from `kt` and `track` by the observation age (≤ 60 s, not on the ground, ≥ 50 kn; server `now` corrects clock skew);
  a new observation blends in over 2 s.
- **Service keys** (`bmmonitor/keys.py`): the app's own keys are never in the repository. `release.yml` runs
  `tools/write_build_keys.py` with GitHub secrets (`WWFF_API_KEY`, `CLUBLOG_API_KEY`, `TRAFIKVERKET_API_KEY`) only in the PyInstaller jobs, writing the masked
  value to `bmmonitor/_build_keys.py` (git-ignored, not in the pip package). A user's own key (Activations → Settings,
  shown only when the package has no key; keyring `wwff-api-key`, lan `SECRET_FIELDS`) overrides it. Without a key the
  WWFF direct route is hidden and APSPOT is used. The mask only stops plain-text searches; a key compiled into a
  program can always be extracted.
- SOTA is not used: its API terms require prior approval for AI-assisted applications.
- **Self-spot**: the form builds `! <POTA|WWFF|SOTA> <ref> <MHz> <mode> [comment] [test]` (≤ 67 characters, one APRS
  message) and sends it with `/api/aprs/send` to `APSPOT`; replies from APSPOT are listed under the form. The command
  bot never answers APRS services (APSPOT, ANSRVR, OTA, EMAIL-2 …) so no message loop can start.

### Browser access on the local network

`bmmonitor/lan.py`. When enabled (and a password is set) the same aiohttp app gets a second `TCPSite` on
`0.0.0.0:<port>` (default 8766); the local site on `127.0.0.1` is unchanged. A middleware tells the two apart by the
local port of the connection. On the LAN port every path except `/login`, `/api/lan/login`, `/api/lan/pair` and `/static/*` needs a
session cookie (`bmm_lan`, HttpOnly, SameSite=Strict). The cookie is `expiry.nonce.HMAC-SHA256`, keyed from the
password hash and a random generation value in the config, so it survives restarts and updates; it is renewed on page
load once half of its 30 days have passed. *Log out remote devices* and mode changes rotate the generation; a password
change changes the hash – both invalidate every cookie. Single logouts are revoked in memory. **Pairing** (`lan.PairRequests`):
POST `/api/lan/pair` from a remote device (only when a password is set) creates a request with a random 24-byte id
(known only to the requester) and a 4-digit code (`secrets.randbelow`); the snapshot key `lan_pair` lists pending
requests (8-char key, IP, sanitized device name, code) and the local UI shows an Allow/Deny prompt. `POST
/api/lan/pair/decide` is REMOTE_DENY. The requester polls `GET /api/lan/pair?id=`; on *allowed* it gets the normal
`bmm_lan` cookie once (`LanAccess.issue`). Limits: 120 s TTL, one pending request per IP, 3 pending in total, 5
requests per IP per 10 min. Login: PBKDF2-SHA256 (200 000 rounds, random salt) hash in the credential store; 5 wrong
attempts per IP → 30 s block doubling up to 15 min. Non-GET requests with a foreign `Origin` are rejected. Always
denied remotely: shutdown, update install, window show, feedback bundle/send, `/api/lan` changes, config keys `lan`
and `ui`, any key/password field (BM API key, APRS passcode, log service keys, aisstream.io key) and connecting or
disconnecting the check-in sheet, feed preview, firewall endpoints, and any change to an address the program itself
connects to (map tile URL, APRS-IS server/port, KISS/AGWPE host/port of the receiver and radios, new feed or net
calendar URLs – enabling, disabling and removing existing ones is allowed), so a remote device can't make the program
fetch from arbitrary hosts on the LAN. Addresses: `Get-NetIPAddress` (Windows), `ifconfig` (macOS), `ip -o -4 addr`
(Linux); IPv6 likewise (`ip -o -6 addr show scope global`, Windows `AddressState Preferred` and not `SuffixOrigin Random`),
keeping only global/ULA addresses (no link-local, temporary, deprecated or Teredo), shown as `http://[addr]:port/` and
added to the TLS SAN. The LAN and HTTPS sites also listen on `::` (asyncio sets IPV6_V6ONLY, so no clash with
`0.0.0.0`); if IPv6 is unavailable only IPv4 is used, cached for a minute and run in a thread; adapter names matching virtual/VPN patterns or CGNAT 100.64/10 are
marked. Tailscale: `tailscale status --json` (PATH, `C:\Program Files\Tailscale\tailscale.exe`, the macOS app bundle or Homebrew; cached for a minute) gives the node's IPv4 addresses and MagicDNS name; those addresses are flagged and listed first in the UI, the MagicDNS name is added to the server certificate's SAN and accepted by the Host check (only the node's own name). Windows firewall: `Get-NetFirewallRule`/`Get-NetConnectionProfile` for status; *Allow* runs an elevated
`New-NetFirewallRule` (TCP ports `port,port+1`, Private profile, program path; every older
`Monitor for Amateur Radio (LAN *)` rule is removed first). The status also reports `old_ports` (rules for a previous
port), and the page then offers *Update firewall rule* through `Start-Process -Verb RunAs` and disables
inbound block rules for the program (created when the Windows prompt was cancelled). *View only* additionally rejects every non-GET request except logout.
**HTTPS** (`lan.https`, `bmmonitor/tlsca.py`): a local CA (EC P-256, 10 years, `tls/lan-ca.*`, key 0600) signs a server
certificate (397 days, EKU serverAuth, SAN = localhost, host name, name.local, 127.0.0.1 and every interface IP);
`ensure_server_cert` re-issues it when the SAN set changes or < 30 days remain, and `Monitor.lan_tls_watch` checks every
10 min and restarts the TLS site. The TLS site listens on LAN port + 1; when it runs, `lan_guard` answers plain-HTTP
remote GET/HEAD with a 302 to `https://<host>:<port+1>` (Host already passed `host_allowed`) and rejects other methods,
except `/bmmonitor-ca.crt` (PEM, `application/x-x509-ca-cert`), which is public on both ports so devices can install the
CA first. Cookies get `Secure` on TLS; the page picks `wss:` from `location.protocol`. QR codes
with `segno`.

**Radio commands** (`features.Commands`): `answer()` may return a coroutine (WX); `MessagingHub.handle_message` then
schedules it and sends the reply when it completes. Order: help words → feed commands (a feed with the same word as a
built-in wins) → `ECHO` (original case kept, max 60 chars) → `WX` → `RST` → `TG` → `NYT` → `KUKA` → bare callsign.
`WX`: Open-Meteo `current` (temperature, RH, wind 10 m in m/s with gusts, MSL pressure, WMO weather code → one word),
location rounded to 0.1°, cached 10 min, reply ≤ 67 chars with the 4-character locator, wind direction as N/NE/… in
every language. `RST`: `Heard` keeps `RSSI`, `BER` and `LossCount/TotalCount` from the Last Heard payload per session
(cleared when `SessionID` changes; zero values mean "not reported"); S-units on the VHF/UHF scale (S9 = −93 dBm,
6 dB per unit); BER ≤ 1 is treated as a fraction.

**Winlink** (`bmmonitor/winlink.py`): no Winlink protocol of our own – Pat (getpat.io) does B2F, CMS login and
transports. We use Pat's internal web API (`pat http`, verified against Pat 1.0.1 source `api/api.go`, `api/mailbox.go`):
`GET /api/status`, `GET /api/config` (mycall), `GET /api/mailbox/{in,out,sent,archive}` (MID, Date, From{Addr}, To, Cc,
Subject, Files{Name,Size}, Unread), `GET /api/mailbox/{box}/{mid}` (+Body), `POST …/{mid}/read` with `{"Read": true}`,
`DELETE …/{mid}`, `POST /api/mailbox/archive` with header `X-Pat-SourcePath: /api/mailbox/in/{mid}` (move),
`POST /api/mailbox/out` form fields to, cc, subject (required), body, date (RFC3339, required), and
`GET /api/connect?url=<alias>` which returns `{"NumReceived": n}` only after the session (timeout 1800 s for HF; HTTP 500
"Session failure" on error). `GET /api/config/connect_aliases` (name → URL) gives the alias list for the *Fetch mail now*
selector; only names and the transport (URL scheme, e.g. `ax25-agwpe`, `ardop`) reach the page because URLs may contain
passwords. A fetch accepts only Pat's aliases or the configured connection; `auto_radio` = automatic fetching over a
non-telnet transport (warning in the UI). Poll every 20 s while enabled; new inbox MIDs (not in `winlink_state.json`; first run primes)
raise an alert (`kind: palvelu`, `service: winlink`) and optionally an APRS/DMR text. Attachments are proxied with
`Content-Disposition: attachment`, `application/octet-stream`, `nosniff` and CSP `sandbox` (Winlink forms are HTML/JS).
Pat detection: PATH (`pat-winlink` on Debian/Ubuntu, `pat`), usual install paths, custom path; `pat version` must print
"Pat v…". Start: `systemctl --user start pat-http.service` if the unit exists, otherwise `<pat> http --addr host:port`
detached (Windows CREATE_NO_WINDOW), output to `pat.log`. LAN: start/detect are REMOTE_DENY, url/pat_path/connect/autostart
are ADDRESS_FIELDS. The tab is added to `hidden_tabs` once (config without `winlink`) when Pat isn't found.
Email address shown = base callsign + `@winlink.org`. **Gateway monitoring** (`gw_calls`, `gw_interval`, `gw_hours`):
`GET /api/rmslist?prefix=<base>&force-download=true` (first base only; Pat downloads `api.winlink.org/gateway/status.json`
with its own key, HistoryHours 48, PUBLIC) — that endpoint has no report time, so when Pat is local we read Pat's cache
`<xdg data>/pat/rmslist*.json` (raw API answer, `LastStatus` RFC 1123) if written within 15 min. States ok / late /
missing; alerts on transitions (`service: winlink-gw`, level bad/good), previous states persisted in
`winlink_state.json` (`gw_prev`) so restarts don't repeat alerts. Manual check limited to one per 2 min.
**Radio connections** (`winlink.radio`: `rigs`, `modems`, `links`; `normalize_radio`): written to Pat with `GET /api/config`
→ `pat_config_apply` → `PUT /api/config` (Pat keeps the password when `[REDACTED]` comes back) → `POST /api/reload`.
Aliases BM Monitor created are tracked in `winlink_state.json` (`pat_managed`) and replaced on the next write; the
user's own aliases are never touched and a name clash is refused. Rigs are `hamlib_rigs["bmm-<id>"]` (tcp only: Pat's
serial Hamlib needs a libhamlib build); each transport section (`ax25` for agwpe/serial-tnc, `ardop`, `varahf`, `varafm`,
`pactor`) gets its `rig`. Alias URLs: `ax25+agwpe:///TARGET?freq=144825`, `ax25+serial-tnc:///…`, `ardop:///…`,
`varahf:///…`, `varafm:///…`, `pactor:///…` (freq in kHz; Pat QSYs and reverts). `bmmonitor/rigctl.py`: `rigctld -l`
model list, `RigProcesses` starts `rigctld -m M -r PORT -s SPEED -T 127.0.0.1 -t 4541+n` for rigs of kind `start`
(restarted if they die, stopped when Winlink is off or the app exits), and `query()` sends `f`/`m` for the Test button.
Gateway picker: Pat's `/api/rmslist?mode=packet|ardop|varahf|varafm|pactor` (cached list, distance from Pat's locator).
Radio settings, rig/modem tests and writing to Pat are local-only (ADDRESS_FIELDS / REMOTE_DENY).
**Logging radio sessions** (`log_qso`, default on, Pat on this computer only): `log_sessions()` tails Pat's event log
(`eventlog.json` in Pat's xdg StateDir – `~/.local/state/pat`, macOS `~/Library/Application Support/pat`, Windows
`%LOCALAPPDATA%\pat`; older Pat: DataDir), offset per file in `winlink_state.json` (`ev_pos`; first sight starts at the end,
shrink → restart at 0, partial last line left for next poll, ≤ 4 MiB per poll). `parse_eventlog()` pairs each `connect`
event (freq `{hz}`, `operation` "connect <url|alias>", aliases resolved via Pat's connect_aliases) with the following
`exchange` event (`targetcall`, `network`, `start`/`end`, `sent`/`received`, `success`). Only successful RF sessions:
network/scheme → ADIF `ARDOP`, `PKT` (AX.25), `PAC`, `DYNAMIC` + `VARA HF` / `VARA FM 1200` (plain `vara`: ≥ 30 MHz = FM);
`tcp`/telnet skipped. `session_adif()` → `QsoLog.add_adif(rec, "winlink")` (CALL = base call, COMMENT with SSID and
message counts; dupes by call/band/±2 min). **Radio command** `WL` / `WL HAE|FETCH|…` (`Commands.wl_command`): own base
callsign only (APRS login or Pat mycall, any SSID) regardless of `commands_all`; status = unread/outbox counts and last
fetch, never senders or subjects; fetch sends an immediate ack via `hub._send_reply` on the command's route
(`hub.cmd_route`) and returns a coroutine whose result (status or error) is the final reply.
**Position report**: Pat's `POST /api/posreport {lat, lon, comment}` → outbox message to QTH (goes with the next fetch);
precision `exact` / `loc6` / `loc4` = centre of the locator square; `pos_auto` once per 24 h (`pos_last` in state).

**APRS radio control** (`aprsrx.radios[].rig`, `rigctl.rig_spec`): `none` / `rigctld` (address) / `start` (model, CAT port,
speed → own `RigProcesses` with ports 4551+n). `AprsRx._rig_loop` polls every 2 s (`f`, `m`) and keeps `rig_state`
(last frequency stays, greyed, when the rig is silent); snapshot `radios[].rig`. `POST /api/aprsrx/rig/freq {id, mhz}` →
`RigDesk.set(id, "freq", hz)`.
**Radio panel** (`bmmonitor/rigdesk.py`, `AprsRx.desk`, `static/js/16-radiot.js`): `GET /api/rig[?id=]` reads the open panel's
radios (`RigDesk.live`: `f`, `m`, `l STRENGTH` at most every 0.7 s; power, squelch, tone, shift and split every 5 s) with
rigctld's extended protocol (`rigctl.ext`, one command at a time, `+cmd` … `RPRT n`). `load_caps` reads `\dump_caps` once per rig
setting (`parse_caps`: modes, levels, CTCSS list, repeater shift, split, RX ranges); a server without it gets frequency and
mode only (`rigctl.plain`). `POST /api/rig/set {id, op, v}`: `freq`, `mode`, `band`, `mem`, `vfo`, `ab`, `aeqb`, `split`,
`level {k: pwr|sql, v}`, `tone`, `shift`; tuning is refused within 5 s of the link's own `tx_at` or when `t` says the radio
transmits. There is no PTT operation. `POST /api/rig/mem {id, mem | null}` stores `aprsrx.radios[].mem` (kept by
`normalize_radios`); null = `default_mem(use, country)`. A/B, band stack and V/M live in `rigdesk.json`.
**LoRa APRS** is the band `lora` in `txroute.BANDS`: default path at most `WIDE1-1`, `digi_to` empty unless the user chooses; no memory
channels or rig control. `stations()` adds `lora: true` when the shown position came through a LoRa radio. The tropo meter leaves out
HF, satellite and LoRa radios. CA2RXU's firmware (`tnc_utils.cpp`, `kiss_utils.cpp`): TCP 8001 as `igate-CALL.local`, KISS only when
enabled in its TNC settings, frames whose source equals the device's own callsign are dropped, letters in an SSID are lost over KISS.
**Own objects** (`bmmonitor/aprsobj.py`, `Station.objects`, `objects.json`, `static/js/18-objektit.js`): `POST /api/station/object
{action: save | send | remove}`; sent with `Station._send` (same radios and path as the beacon), second radio transmission after 2 min, then
every `every` minutes; three kill packets (0, 1 and 5 min) on removal or expiry. A name already used by another station within 24 h is refused.
**Station card and following** (`bmmonitor/aprsfollow.py`, `AprsRx.follow`, `follow.json`, `static/js/17-asemakortti.js`): `GET
/api/aprsrx/station?call=&period=`; tables `track` (network positions of followed stations) and `sta_info`; events in `watcher.alerts`
(`service` `aprsfollow` / `aprsemg`); emergencies: Mic-E message bits 000 or `!EMERGENCY!`. The card's `dev` comes from
`aprsdevice.identify` (tocall patterns, Mic-E suffixes; `static/aprs-devices.json` is made by `tools/make_aprs_devices.py`) and `freq`
from `aprsfreq.parse_freq` (freqspec.txt, amateur bands from 28 MHz, APRS channels excluded). Tuning: `POST /api/rig/set {op: "chan",
v: {hz, tone, sh, of}}`, FM. Own frequency: `beacon.freq` = off | fixed | rig, first in the position comment (`Station.own_freq`).
**Waiting messages** (`bmmonitor/aprswait.py`, `MessagingHub.waiting`, `waiting.json`): `POST /api/aprs/send {…, wait: 6|24|72|168}`, `POST
/api/aprs/wait {id, action: send | remove}`. `heard()` is called for every packet from RF and APRS-IS (filter `b/CALL`); the message leaves
4 s later, and without an acknowledgement it waits for the next hearing (at least 2 min) with the same message number.
**Queries** (`bmmonitor/aprsquery.py`, `messaging.queries`): directed `?APRSx`, `?PING?`, `?VER?` to the message or beacon callsign; one
unacknowledged reply the same way, amateur callsigns only, 6 per station and 15 in total per 10 min, beacon at most every 2 min.
**Beacon guard:** entries with `aprs: true` are the radio's APRS channels. `RigDesk.aprs(id)` is None without radio control,
without such entries or without a home country (defaults only); False makes `TxRoutes.link()` and `tx_bands()` skip the radio.
HF channels are compared by tone centre (dial ±1700 Hz by sideband, ±1 kHz), VHF/UHF by ±5 kHz. Going to an APRS channel clears
shift, tone and split. `TxRoutes.waiting()` lists the radios the beacon waits for (nobody else transmits on that band), with `to` = the
channel the app can return to (`RigDesk.home`: last APRS channel used, else same band, else the first); `Station.beacon_wait()` puts it in
the state as `station.beacon_wait`, and `POST /api/rig/set {op: "aprs"}` tunes there. Waiting is not an error: `Station.run` polls every
5 s and sends a due beacon `BACK_WAIT` (10 s) after the return. Radio type `rig` has no link and works with APRS reception off.
**CAT and PTT on one port** (Digirig Mobile): `radios.rts_shared` or `rig.rts` → `rigctld -P RTS -p <CAT port>`, and Direwolf keys
through the rig (`PTT RIG 2`), because rigctld holds the port and an open port would otherwise keep RTS up.
Rig settings are an address list for the LAN rules (`lan._rig`); `rig/test` and `findradio` are REMOTE_DENY.
**TNC-2 text mode** (`tnc2`, receive only): on connect the program sends `^C`, `ECHO OFF`, `MONITOR ON`, `MRPT ON`,
`HEADERLN OFF`, `MCOM OFF`, `MSTAMP OFF` (unknown commands are ignored by the TNC) and `Tnc2Decoder` turns monitor lines
`SRC>DEST,DIGI*,PATH[ <UI R>]:info` (header on its own line also accepted) into AX.25 UI frames; digis up to the last
starred one get the H bit. The header suffix accepts `<…>` and `[…]` in either order.
**Yaesu FTM, receive only** (`yaesu_rx`, in `RX_ONLY`; 0.44.0b4): FTM-100/300/310/400/500 with COM PORT → OUTPUT: PACKET
prints `SRC>DEST,PATH [dd/mm/yy hh:mm:ss] <UI R>:` with the info on the next line (sample from an FTM-310DE in
`tests/data/ftm310_packet.txt`). Same `Tnc2Decoder`; a header-only line while a header is pending replaces it (packet
without info). The port is opened with `rts=False`, `dtr=False` before `open()`, no init commands are written,
`self.ser` stays `None` (only `_port` for closing) and `transmit()` raises before touching the port; `tx` is forced
off in `normalize_radios`. `classify` returns `yaesu` for `] <UI…>:` lines, and *Find my radio* offers the type.

**Find my radio** (`radios.find_radios`): all serial ports in parallel, each opened with RTS/DTR low, listened at
9600/57600/19200/38400/115200/4800/1200 for 4 s, nothing written; `classify` → kiss / yaesu / text / noise / silent.

**APRS-IS master switch** (`messaging.enabled`) is in the header of *APRS → Settings → APRS-IS connection and recipients*;
the Feeds tab shows the state with a link (`a[data-mencfg]`).

**Splash screen**: inline HTML/CSS/ES5 at the top of `index.html`, so it shows before (and without) the main script, in
the app window, browser and LAN devices alike. The server replaces `__BMM_VERSION__` and `__BMM_LANG__` when serving the
page. It is hidden on the first state; after 12 s without the main script or 20 s without state it shows an error and a
reload button. Arcs pulse in turn unless `prefers-reduced-motion`.

## Open data services

| Service | Endpoint | Notes |
|---|---|---|
| Lightning | FMI WFS `fmi::observations::lightning::simple` (`parameters=cloud_indicator`, bbox, last hour) | `cloud_indicator` 0 = ground flash |
| Weather warnings | `https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml` (CAP 1.2 in Atom) | municipality polygons → point-in-polygon; short text from `event`, `eventCause`, `color`, `onset/expires`, `probability` |
| Weather warnings (US) | NWS `api.weather.gov/alerts/active?point=<lat>,<lon>` (GeoJSON, point rounded to 0.01°, User-Agent + `Accept: application/geo+json`) | server filters by point; status `Actual` only; colour from CAP severity (Extreme red, Severe orange, other yellow); HTTP 400/404 → "not in the United States" |
| Weather warnings (Canada) | ECCC `api.weather.gc.ca/collections/weather-alerts/items?bbox=…` (OGC API, GeoJSON, ±0.6° box) | point-in-polygon on the (Multi)Polygon; `risk_colour_en` (statements → yellow); `status_en` ended → Cancel, continued → Update; English or French text by UI language |
| Space weather | NOAA SWPC `json/planetary_k_index_1m.json`, `products/alerts.json` | flare and K-index warnings parsed from message text |
| Aurora | FMI WFS `fmi::observations::magnetometer::simple` (`MAGNX_PT1M_AVG`) | hourly range of the X component at the nearest station; cloud cover from `fmi::observations::weather::multipointcoverage` (`n_man`) |
| Radiation | FMI WFS `stuk::observations::external-radiation::latest::multipointcoverage` | `DR_PT10M_avg` µSv/h, station names included |
| Radiation (Safecast) | `https://api.safecast.org/measurements.json?latitude&longitude&distance(m)&captured_after&order=captured_at desc&per_page=1000` | location rounded to 0.1°; no `captured_before` (with it the API ignores `order` and returns the oldest rows first); max 1000 rows, so a 2 h window; future timestamps and bGeigie drive imports (`measurement_import_id`) dropped; cpm ÷ 334 = µSv/h (LND 7317); per device the median of its 5 latest readings; one-off points dropped if fixed devices exist; alert from the median of the stations within the radius |
| Road traffic | `https://tie.digitraffic.fi/api/traffic-message/v2/{traffic-announcements,roadworks,weight-restrictions,exempted-transports}?from=<now>` (v2 since 0.41; enum values like `road work` are normalized to `ROAD_WORK` by `traffic_v2_norm`) | requires `Accept-Encoding: gzip`; precise place from `alertCLocation.name` of primary/secondary points |
| Road traffic (Sweden) | Trafikverket `POST https://api.trafikinfo.trafikverket.se/v2/data.json` (XML query, `Situation` 1.5, `INCLUDE` fields; key `keys.trafikverket_key()` = build key `TRAFIKVERKET` or env `TRAFIKVERKET_API_KEY`) | `WITHIN … shape="center" radius="<m>m"` on `Deviation.Geometry.Point.WGS84` (radius + 20 km); if the server rejects it (HTTP ≥ 400 other than 401/403) the whole country is fetched; WKT → lat/lon, distance filter in the app; type from MessageType/MessageCode (Vägarbete → ROAD_WORK, restriktion → WEIGHT_RESTRICTION, else TRAFFIC_ANNOUNCEMENT); data CC0 |
| Road traffic (Lithuania, 0.49) | Via Lietuva `https://restrictions.eismoinfo.lt/` (JSON, no key, CC BY 4.0; the documented open data address, not the `eismoinfo-backend` services of the web map) | the nationwide list, cached 10 min, filtered by radius or road number in the app; `type` CONSTRUCTION → `ROAD_WORK`, HAZARD → `WEIGHT_RESTRICTION` for bridges with a limit, else `TRAFFIC_ANNOUNCEMENT`; `subtype` and restrictions (speed, width, height, weight, axle weight, closed) are translated, the Lithuanian description is shown as is; restriction codes without a published meaning (LD, SVKD) are ignored; `polyline` = "lat lon lat lon …"; no accidents in the data |

Short message rules (traffic): `<Tie N | street> <municipality>, <place>: <event>, <effects>`; to fit 67 characters
the least important effects are dropped first, then a segment is reduced to its start point, then the place name
is shortened, and finally the precise place is omitted.

## Build and release

`.github/workflows/release.yml` runs when a new `__version__` (no existing `v<version>` tag) reaches `main`, on `v*` tags or manually: PyInstaller builds on `windows-latest` (one-file exe without
console + Inno Setup installer from `installer/windows.iss`), `macos-15-intel` (universal2 `.app` → `.dmg`, built with the python.org universal2 Python and x86_64+arm64 wheels fused by `delocate-merge`),
`ubuntu-22.04` (one-file binary), plus wheel/sdist; all artifacts and `SHA256SUMS.txt` are attached to a GitHub
release. `.github/workflows/ci.yml` runs the test suite on all three operating systems.


## Languages

`bmmonitor/i18n.py` holds the program's own texts (errors, alerts, radio replies) with the Finnish text as the
key: `tr("Virheellinen kutsu: {x}", x=c)`. The UI dictionary is `bmmonitor/static/i18n.js`; the page is written
in Finnish and a `MutationObserver` translates every text node and `placeholder`/`title` attribute, so newly
rendered parts are translated too. Sentences with variable parts use `T("… {n} …", {n})`. The tests check that
placeholders match between the languages. The other languages are in `static/i18n.<lang>.js` and
`bmmonitor/i18n_<lang>.py` with the English text as the key (de, es, fr, it, sv, nb, da, is).

## Help and troubleshooting (assistant)

`#helpBg` is built entirely in the page, without AI or network requests. `helpBuild()` indexes the *translated*
text of every `h2`/`h3`/`h4`, `label`, `.hint`, `summary` and button inside `main section[data-tab]` (hidden tabs
and `[data-noi18n]` blocks are skipped), with the tab and heading chain as the path; the index is rebuilt when the
dialog opens, so it follows the current language. `helpSearch()` normalises diacritics (also ø, æ, ß, þ, ð), requires
every query word in the text or path and weights headings > labels/buttons > hints. `helpGo()` opens the tab, unfolds
the parent sections and `details`, scrolls, highlights and focuses the field (a `label` resolves to its control).
`helpTopics()` returns rule-based checks from the current snapshot `S` and config (`{ok: true|false|null, t, go}`),
where `go` is `#id` of a field or a `data-fold` key.

## APRS bulletins and ANSRVR groups

- `bmmonitor/bulletins.py` (`MessagingHub.bln`). `handle_message` sends addressees `BLN[0-9A-Z][A-Z0-9]{0,5}` to the
  board (group bulletins need a numeric line); with `bln` off they fall back to "all heard traffic" as before.
  Received bulletins are keyed by sender + addressee (new text replaces, repeats counted, routes merged), shown 24 h.
- APRS-IS filter adds `g/BLN*` when `bln` and `bln_is` are on. APRS-IS bulletins are kept only if the sender's prefix
  location (`prefixes.call_latlon`) is within `bln_km` (300/1000/3000, 0 = all) of home, or the group is in
  `bln_groups`; NWS/SKY/CWA/BOM are skipped. Radio bulletins are always kept (subject to `bln_groups`).
- Own bulletins (max 10, `bulletins.json` in the config dir): unnumbered `:BLNxxxxxx:text` (ASCII, ≤ 67 chars) at
  0 s, 120 s, 600 s and then every 1200 s (RF/both) or 1800 s (IS) until the chosen 1–24 h end; `MessagingHub._bln_loop`
  every 15 s (`bln_tick`); RF via the normal radio queue (`("bln", from, info)`, same rate limits).
- ANSRVR: `group_cmd` sends `J`, `U`, `CQ group text` (locally limited to once per 30 min per group, as ANSRVR allows)
  or `K` as normal acked messages to ANSRVR; `messaging.groups` holds joined groups; `keepalive` sends one
  `K g1 g2 …` every 6 h (ANSRVR drops members after 12 h). Incoming messages to the own call starting `CQ <group>` for a
  joined group get `group` in `aprs_msgs` (badge in the UI).

## Log services: Wavelog / Cloudlog, Club Log, HRDLog.net

- `qso.SERVICES` = qrz, eqsl, hamqth, wavelog, clublog, hrdlog; every service has `<svc>_status/logid/error/time`
  columns (migration in `QsoLog.__init__`), the same queue (`queued` → ok / error (retry after 5 min) / failed / auth /
  skip for internet-assisted) and ↻ retry. `NO_EDIT` (eqsl, wavelog, clublog): an edited contact stays `ok` (no edit API).
  Secrets in the keyring: `wavelog-api-key`, `clublog-app-password`, `clublog-api-key` (own, optional),
  `hrdlog-upload-code`.
- **Wavelog / Cloudlog** (API v1): `POST {url}/index.php/api/qso` JSON `{key, station_profile_id, type: "adif", string}`;
  201 `status: created` (with `adif_errors` > 0 and "Duplicate" = already there → ok), 401 → auth. Test:
  `GET {url}/index.php/api/station_info/{key}` lists station profiles. `wavelog_url` is normalised (`wavelog_base`);
  a LAN client cannot change it (address field).
- **Club Log**: `realtime.php` (email, password = app password, callsign, adif = one record, api) – at most one per sync
  round (60 s); 4 or more queued → one `putlogs.php` multipart upload (Club Log asks not to send batches serially).
  200 = OK/Duplicate/Modified → ok, 400 → failed, 500 → retry, **403 → `clublog_stop`**: nothing is sent until the email,
  app password, callsign or own API key changes (Club Log blocks IPs that ignore 403). The app's API key comes from
  the GitHub secret `CLUBLOG_API_KEY` via `tools/write_build_keys.py` into the packaged builds only (`keys.built_in("CLUBLOG")`);
  the user's own key overrides it.
- **HRDLog.net**: `POST robot.hrdlog.net/NewEntry.aspx` form `Callsign, Code, App, ADIFData`; `<insert>1` ok, `<insert>0`
  already there (ok), `<error>` with code/user/callsign → auth. Edit = `Cmd=DELETE` with `ADIFKey` (CALL, QSO_DATE,
  TIME_ON, BAND kept in `hrdlog_logid`) + insert; remote delete the same way.

## Awards (DXCC, VUCC) and contests

- `dxcc.py`: `static/dxcc.json` (rows `[code, name, continent, flag, deleted, prefix regex head]`, made by
  `tools/make_dxcc.py` from k0swe/dxcc-json, Apache-2.0). `lookup(call)`: prefix part (`DL/OH2BEA` → DL, suffixes /P /M
  /QRP ignored, /MM /AM → none), longest regex head match; special rules for Russia (district digit, 2F/2K Kaliningrad),
  UK M/2 prefixes (as G), FT5Z → FT/Z, SV…/A Athos, R1F Franz Josef Land. ADIF code (`DXCC`).
- `qsos.dxcc` (INTEGER, filled from the prefix on migration and on insert; a changed callsign recomputes it), `stx`,
  `srx` (contest exchange without RST). ADIF import/export: `DXCC`, `STX`/`SRX` (digits) or `STX_STRING`/`SRX_STRING`.
  A LoTW confirmation's `DXCC` overwrites the stored value. CSV has the new columns.
- `awards.summary(db, qsl, direct_only)`: worked = in the log, confirmed = any of the chosen `qsl_<svc>` columns;
  `direct_only` drops PROP_MODE INTERNET/RPT/ECH; SAT is its own band. Returns the entity list (bands/mode classes
  worked/confirmed), 4-character grids (all and per band, 1 = worked, 2 = confirmed), VUCC targets and the band × CW/PH/DG
  matrix (digital voice counts as phone). `GET /api/log/awards?qsl=lotw,eqsl,qrz&direct=1`. `is_new()` feeds the log form
  through `POST /api/activations/ref` (`dxcc`, `dupe`, `contest`).
- `contest.py`: `log.contest` = {on, id, since, serial, next, exch, dupe (band_mode | band | once), cab {...}};
  `normalize_contest` (restart sets `since` and `next = 1`; header texts without line breaks). In contest mode
  `QsoLog.add`/`add_adif` fill `contest_id` (unless the form sent one) and `stx`; a numeric `stx` ≥ `next` advances the
  serial. `find_dupe` looks at the same contest since `since`, exact callsign. `GET /api/log/contests` (sessions split by
  > 3-day gaps), `GET /api/log/cabrillo?id&start&end` (Cabrillo 3.0, CRLF; kHz on HF, band designators from 50 MHz up;
  modes CW/PH/FM/RY/DG; empty exchange tokens as "-").

## openSPOT hotspots (0.40)

`bmmonitor/openspot.py`, Tools tab section `tool-osp`, routes `POST /api/openspot` (actions save/remove – local machine
only –, reconnect, quickcall, profile, sms) and `GET /api/openspot/backup?id=` (local only). Config `openspot.devices`
(`id`, `name`, `host`, password via `secret_store` name `openspot_<id>`; excluded from the settings backup), at most 4.
The model is detected: `GET /check` with a `product` → openSPOT3 style (github.com/sharkrf/osb-http-api: `/gettok`,
`/login`, then WebSocket `ws://host/<JWT>` with subprotocols openspot3/openspot4/openspot2; push messages status, state,
connectedto, connector, modemmode, batt, wifirssi, calllog, callupdate, ta, rxsms, txsms, info; requests
`{"type","cgi","id","data": stringified}` answered by `resp`). Otherwise `gettok.cgi` → 1st generation
(github.com/sharkrf/osp-http-api: `*.cgi`, `status.cgi` polled every 2 s, `cpsettings`/`modemmode` every 60 s,
`status-dmrsms` every 3 s in DMR mode; an unchanged `rx_msg` is added once). Login: SHA256(token + password) lowercase hex.
WebSocket close code 4000 (another session, e.g. the device web UI) or three 403s within 5 min pause the device until the
user presses Reconnect, so the app and the web UI do not keep kicking each other out. Not touched: password, network,
modem calibration, reset, firmware, `bmmsettings` (BrandMeister API key). Demo mode shows a simulated openSPOT3.

## openSPOT3 APRS, POCSAG, profile restore; DAPNET; ACARS/VDL2 (0.42)

- **openSPOT3 APRS:** push `aprsmsgqueue`/`aprsmsg`/`aprstxmsgwaitack`/`aprstxmsggotack`/`timeout`/`cancel` → `st.aprs`
  (40 kept, dedup by id+direction); send `POST aprsmsgsend {addressee, msg, send_unconfirmed:0}` (action `aprs`, 67 chars).
  The sender callsign is read from `aprssettings` (callsign only). The APRS tab merges `st.aprs` and `st.sms` of every device
  into its message list; *Send via* (`rVia`) sends a reply through `aprs` or `sms`.
- **POCSAG:** `pocsagmsgqueue`/`pocsagqueuedmsg`/`pocsagmsgsent`/`pocsagmsgtimeout`/`pocsagstate`, `dapnetbgstate`;
  send `POST pocsagmsg {dst_ric, msg, alert_type}` (RIC 1…2097151, 80 chars). The frequency is read from `pocsagsettings`.
- **Restore:** `POST /api/openspot/restore?id=&profile=` with the raw backup (≤ 64 KiB, local machine only). Only an
  openSPOT3 and only a profile other than `active_cp` (no reboot). `config-import` without data → `chunk_size`, then chunks
  `{profile_nr, config_size, config_crc: crc32 hex, chunk_nr, chunk}` until status 2; 3–6 are errors.
- **DAPNET** (`dapnet.py`): config `dapnet` {user, group, password via `secret_store` `dapnet_password`}; action `dapnet`
  → `POST https://hampager.de/api/calls` Basic auth `{text, callSignNames, transmitterGroupNames:[group], emergency:false}`;
  80 chars, ≤ 10 recipients, at most one message per 10 s; the last 20 sent are kept in memory.
- **ACARS/VDL2** (`acars.py`): config `acars` {enabled, udp "5550, 5555", tcp "host:port, …", text_only}. UDP listeners
  (0.0.0.0) and TCP clients (newline-delimited JSON, reconnect 5 s … 5 min). `parse()` handles acarsdec/vdlm2dec flat JSON,
  dumpvdl2 `vdl2.avlc.acars` and dumphfdl `hfdl…acars`; dedup by (reg|hex, label, msgno, text[:80]); 500 kept in memory.
  `GET /api/acars[?all=1][&hex=…]`; the ADS-B card shows the latest three messages with the same ICAO hex or registration.
  Fragments (`part`, libacars "reassembly"/"assstat" = in progress, or "skipped" with more blocks or a block letter after A) of one
  message share a row: `_join()` merges them in block order within 900 s (60 s without a message number), " … " marks a gap and `k`
  keeps the row's key stable. The complete message replaces them.
  ATN B1 CPDLC (`avlc.x25…cpdlc` of dumpvdl2) is turned into text by `cpdlc.py` (label "CPDLC", `atc` = [{l template, v values}],
  `ack` = logical acknowledgement only, hidden in the text-only list); the registration comes from other messages of the same address.
  Plain-language view (0.56.0b5): `static/js/23-tulkki.js` loads `static/vendor/acars/acars-decoder.js` (built with
  `tools/make_acars_decoder.sh`) and `airports.json` (`tools/make_airports.py`) when the first message is shown. Everything runs in the
  browser; `TK_TITLE`, `TK_ITEM`, `TK_ENGINE` and `TK_ATC` hold the translated titles, fields and phrases, the rest stays in English.
  0.56.0b6: `tkFault()` reads reports such as `3443F0017 31Dec2026 13:32:14 CRUISE 0` as an ATA chapter, phase and time. The shorter
  form `344C12` is a cockpit message: ATA chapter and section, level (W warning, C caution, A advisory, S status, N info) and number. `TK_A220` names a
  few of them. `tkAtr()` reads ATR 42/72 reports (`A24/ATR72500…`: 22 flight faults, 23 ground test, 24 alert in flight). `tkRoute()` reads `/AY0145/ALL01/311226/EFHK/VTBS/VTBU/…` (flight, date, route, alternate, time). `acFold()` puts repeats of the
  same message within 10 min on one row. `tkCut()` shortens raw data to about 200 characters
  or two lines and readable text to about 900 characters.
- **VDL2 channels** (`sdr.py`): `vdl2_channels(country, own)`; a stick's own list is `vdl2` (136.400–137.300 MHz in 25 kHz steps, at most
  8, missing = automatic). `vdl2_center()` moves the centre by 12.5 kHz when 136.850 is chosen, so that no channel sits on the DC spike.
  `_channel()` counts messages and frames per channel; the snapshot has `chan` = [[hz, messages, frames, last], …].
- **Classic ACARS on a stick (0.56.0b9)**: uses `acars` and `msgs` (VDL2 and ACARS in turns, `CYCLE`, `SLOT`). rtl_sdr or `airspyrx -o acars`
  → `acarsdec --iqfile file=-` (built with cJSON and libacars, no device drivers; `-` = standard input is our one-line change, because a Windows pipe cannot be opened as /dev/stdin) → JSON lines. `acars_channels(country, own)` gives the
  ITU region's channels, `mid_center()` a centre halfway between two channels (no channel on the DC spike), `acars_rate()` 1.2 or 2.4 MS/s
  (an Airspy always 2.4). `normalize_channels()` accepts 118–137.3 MHz, 8 channels and a span of `CH_SPAN`. One stick per mode, so two sticks
  can listen to VDL2 and ACARS at the same time. A strong signal leaks to neighbouring channels: `_acars_read()` waits 0.4 s and keeps the
  strongest copy. The snapshot has `achan` for ACARS next to `chan`; the counters are in `poa` and `msg`.
- **State left in the dongle (0.58.0b5)**: direct sampling turns off one ADC input of the RTL2832U (demodulator register 0:08), and the chip keeps its registers as long as USB gives it power.
  librtlsdr 2.0.3 writes the register again only for R820T and R828D, so FC0013, FC0012, E4000 and FC2580 dongles stayed deaf after HF until they were unplugged. `tools/rtl_sdr.patch` turns both inputs on when a
  dongle is opened and after direct sampling. `tools/sdrtest/regs.c` runs the real driver against a simulated chip that keeps its registers, for every tuner (part of the `fake` build). rtl_test only counts samples,
  so `run_levels()` also reads a quarter of a second at 162 MHz and reports the variation of I and Q; `dead()` tells when one or both are silent.
- **Identical dongles (0.58.0b5)**: many dongles have the serial number 00000001. The bundled rtl_test prints the USB port and address (`rtlsdr_get_device_port()` in `tools/rtl_sdr.patch`), `sdr/ports.json` and
  `sdr/tuners.json` remember the last port and the tuner of each dongle, and `tell_apart()` chooses the stored number `n` (part of the dongle's id): same port and no conflicting tuner, then same tuner, then anything
  without a conflict, and a dongle not seen before gets a new number. The tuner is read by opening the dongle for a moment (`run_tuner()`), only when it has just been plugged in and there is a risk of a mix-up; the
  address changes every time, so a running dongle is never opened. A system rtl_test prints no port, and then only the order of the list tells them apart, as before.
- **Listening and waterfall (`hfrx.py`, 0.57.0b1)**: rtl_sdr (`-D`/`-I` direct sampling, `-T` bias-T: `tools/rtl_sdr.patch`) or `airspyrx -o iq`
  → I/Q at 1.2 MS/s → `tools/hfdec`. hfdec picks one channel (two decimation stages to 48 kHz), demodulates (USB, LSB, CW, AM, FM, digi), decodes
  FT8/FT4 and computes waterfall rows. `HfRx.center()` keeps the stick on the same centre (`window()`: a narrow band's middle, otherwise a 500 kHz
  grid) while the channel stays within `SPAN` = ±480 kHz; then only the control file changes and nothing restarts. The control file (`sdr/hf/ctl`)
  has one fixed-length line `HR1 <n> <dial> <offset> <mode> <ft> <squelch> <rows> <n>`, read every 40 ms; equal numbers = completely written.
  FM squelch compares noise above speech (5.5 kHz) with the level of plain noise, so it does not depend on gain. `/ws/hfrx?audio=1&spec=W|N`: JSON
  text (level, squelch, decodes) and binary frames `A` (2-byte header + 12 kHz int16) and `W`/`N` (header `<cxHfd`: type, count, Hz per point,
  centre; then one byte per point, dBFS = (value − 255) / 2). `W` = whole 1.2 MHz, `N` = 48 kHz around the channel, about 12 rows/s; rows are computed
  only while somebody watches. `static/js/25-vesiputous.js` draws them; `wfPick()` turns a click into a dial frequency (FM: channel raster).
- **Whole 2 m band with one dongle (use `v2`, 0.60.0b1)**: the same chain at 2.4 MS/s (RTL) or `airspyrx -o acars` (also 2.4 MS/s). `hfdec --pkt <offset>,<half width>` demodulates up to
  four packet channels all the time next to the channel you listen to, and writes them as `P` frames (channel number + 24 kHz int16). `SdrHub.radios()` turns the dongle into two receive-only radios, `<id>`
  (the country's APRS frequency, band `vhf`) and `<id>s` (145.825 MHz, band `sat`), each with its own Direwolf; `HfRx.read()` hands the audio to `BandFeed`, which writes it to Direwolf's stdin. The dongle's
  process belongs to the hub, so a change of gain or a short break does not restart Direwolf. `v2_window()` picks the centre so that both packet channels always fit (±1.08 MHz), keeps it as long as the listening
  frequency fits, and keeps the packet channels 15 kHz away from the centre, where some tuners have a spike. The listening frequency has its own setting (`sticks[].v2`), so the HF frequency is not lost.
  - *Cost*: hfdec moves the filter's coefficients to the channel instead of mixing the whole band, so an extra channel costs about 0.7 % of one core on the development machine (2.3 GHz Xeon); both packet
    channels, FM and the waterfall together 3.2 %. The filter loops use explicit 4-float vectors: GCC's own vectorisation at -O3 was about four times slower. Every 10 s hfdec reports its CPU use and missing samples
    (`{"load", "lost"}`), shown in the dongle's report and as a warning when samples go missing.
  - *Filter width* ±6 kHz: 100 simulated packets at C/N 9.5 dB (12 kHz) gave 88 decoded, rtl_fm with the settings of use `aprs` 70; 5 kHz deviation with 3.5 kHz frequency error still decoded fully at 14 dB.
- **Aircraft from messages (0.56.0b7)**: `vdl2link.py` reads the frames without text: XID from an aircraft (`ac_location` with 0.1° and
  1000 ft resolution, `dst_airport`), XID from a ground station (`nearest_airport_id`, `airport_coverage`, `gs_location`) and the ATN
  logon (`atn_context_mgmt_logon_request`: flight, departure, destination). `GET /api/acars` returns them as `air` and `ground`; `news`
  in the state tells the browser to fetch again. `static/js/24-viestikoneet.js` combines them with positions the interpreter finds in the
  texts (`tkPos`), drops aircraft that ADS-B already shows, positions older than 30 min and VDL2/ACARS positions more than 600 km from
  home, and draws the rest on the ADS-B layer (`msg: true`). Setting `adsb.msg_pos`. Nothing is sent anywhere.
- **ADS-C version 2 and connection rows (0.56.0b8)**: `vdl2link.adsc()` reads `avlc.x25…adsc_v2` (periodic, event and demand reports:
  position, ground vector, wind, temperature, named waypoints of the extended projected profile). A report is a normal message with label
  "ADS-C", an `adsc` object and a text line composed by the app. `event()` turns link frames into rows without text (`link.k` = LE, LE_R,
  HO, LPM, LCR, LOGON, LOGON_R, CONTACT, ADSC); at most 120, repeats within 120 s share a row (`n`). Each ground station has one GSIF row.
  They are returned by `GET /api/acars?all=1` in addition to the 300 messages. S frames are never listed.
- **Partial messages (0.56.0b8)**: `num` and `blk` tell the message number and the blocks heard. `tkPartial()` reads the `/N1…` and `/N2…`
  lines of Airbus engine reports (N1 command, N1, N2, EGT in tenths) when the start is missing. `tkClean()` removes a leading `//` and a
  trailing comma before a second decoding attempt. Since 0.57.0b2 the message number may start with a digit (`809A`, Airbus A220), a message
  whose blocks are all heard out of order is completed by `_join()`, and a repeated block of a complete message is dropped.
- **Airline formats read by the app (0.57)**: `tkRoute()` Finnair flight information, `tkMove()` Royal Air Maroc OT/ON/IN/CLS/OPN and the flight
  summary (fields are shown only when times and fuel add up; crew is only counted), `tkItt()` A220 report R641 (turbine temperature).
  Since 0.58 in `26-viestimuodot.js`: `tkAirPos()` label 10/11 position reports (also used by the map), `tkCruise()` Boeing 737 engine reports in three layouts (shown only
  when static and total temperature fit the Mach number), `tkPrm()` A350 status data, `tkWindReq()` REQPWI; `tkOpened()` gives the text that the library
  unpacked from a MIAM (MA) message, and the row shows it instead of the packed one, `tkGenx()` GEnx reports to ILNGE7X, `tkSsr()` IATA assistance codes, `tkFree()` label 80 free text.
  Since 0.58.0b2: `tkAirPos14()` label 14 position reports (an ambiguous coordinate format is shown rounded and not put on the map), `tkEngCrz()` also reads `TKO…` take-off reports,
  `tkTrack()` Boeing 737 MAX position lists (every point goes to the aircraft's trail; times are checked against the reception time), `tkFlr()` Airbus faults, `tkRes()` acknowledgements,
  `tkReport()` details for ACMF, FDE and A350 REP004, and `tkPart()`: an incomplete message whose beginning was heard is interpreted like a complete one, without its last, possibly cut field.
  Since 0.58.0b3: `tkNum()` separates thousands only at the start of a number that does not begin with zero; counters, serial numbers and codes are shown as they are. `tkNice()` rewrites the library's wind, weather and route
  values, `tkFuel()` gives the fuel of `POSN…` (hundreds of pounds) and label 38 (hundreds of kg), `tkLinkState()` label SA, `tkFde()` Embraer E190 FDE and MM lists
  (code names are not known), `tkWx81()` A330 weather, `tkEcam()`/`tkLru()` names of Airbus warnings and devices. Cruise performance reports are not used for positions (0.1° resolution, measured up to 30 min earlier).
- **Late positions (0.59.0b1)**: `tkPos()` returns also `at`, the UTC second of the day inside the message. `tkPosTime()` turns it into the real time of the position (an aircraft without a link can send a report
  hours later), and the map uses that time. `tkAirPosCas()`, `tkSs()` and `tkEngTko()` show their fields only when airspeed, altitude, Mach number and temperatures agree (`tkMach()`), `tkA02Pos()` reads position and wind
  from the last rows of an Airbus performance report (shown only, not used on the map).
- **Airline messages (0.59.0b2)**: `29-yhtioviestit.js`, entry point `tkCompany()`. Turkish and AJet labels 16 and 23–33 (`tkTurkText()`; meanings come from the order of the messages of one turnaround, so they are marked as probable),
  fuel and weight of QP/QQ/QR/QS (`tkOooi()`), Boeing 737 reports TKO/CRZ/STR/FLS (`tkEngTc()`, `tkEngStart()`), further position reports (`tkAirPosMore()`, also used by the map), SF Airlines plain text reports (`tkSfRep()`), Boeing 787
  fault list (`tkRte()`), undelivered gate list (`tkGates()`), ground station squitter (`tkSquit()`). Crew numbers and names in label 33 are not shown in the interpretation. Pegasus events are listed without a meaning. `tkClockOff()`
  compares the date and time in a message with the reception time; a wrong clock is reported and never makes a position look old. No regular expression may use lookbehind (Safari before 16.4).
- **More airline formats (0.59.0b3)**: Sichuan label 14 and Longhao labels 16 and H1 `ADSB…` positions (`tkAirPosMore()`), Rossiya label 39 and load sheet confirmations (`tkSmall()`), the header of Boeing 737 engine reports (`tkAcms()`;
  the columns of its tables are not known), Belavia's `*VALUES` cruise report (`tkEngVal()`), engine values from the tail of an Airbus takeoff report (`tkEngTko()`, rows `/S1…/S2…`) and the ATR engine report (`tkAtrEng()`).
  Fuel in `POSN…` and `PRG/…` is now always hundreds of pounds: weight and fuel of SAS and Norwegian agree with it, and no airline has contradicted it. A weight given in pounds is shown in tonnes with the pounds in parentheses.
  `tkOldDay()` adds the date when the aircraft's own time is over six hours older than the reception. `acFold()` keeps repeated "link established" rows (label SA) of one aircraft on one row. `FIX` in `tools/make_airports.py`
  gives the name people use (LIMC = Milan Malpensa), because the source has the municipality where the airport is (Ferno).
- **Message types (0.58.0b2)**: `28-viestilajit.js`. `tkKind()` gets the type from the interpreter's title (`TK_KINDS`; a test checks that every title has a type and that translations do not mix types).
  The settings hold the hidden types, so a new type is visible at once: `adsb.msg_hide` (map, default `ack`) and `acars.hide` (list). All messages are still received, because they give aircraft positions.
- **Airline names, map rows and message file (0.58)**: `27-viestiapu.js`. `tkAirline()` maps the flight code to a name with `airlines.json` (tools/make_airlines.py, Virtual
  Radar Server standing data, CC0; codes shared by several airlines are left out unless one is listed in `PICK`). `acBar()` puts `#covMsgs` inside the
  Leaflet container (`adsb.msg_rows` 0–3) and `--acbar` lifts the attribution above it. Temporary: `AcarsFeed.old` keeps messages that dropped out of the list (24 h, in
  memory), `/api/acars/dump` returns them, and `acDump()` builds the JSON file in the browser with the interpretation level of each message; `acMask()` hides crew names in known formats.
- **Split MIAM files**: dumpvdl2 is built with zlib (inflate only, static), so libacars reassembles and unpacks files sent as "F" and "S"
  frames. `_file()` in `acars.py` keeps the parts on one row (`mf` = file id, `seg`) and takes the inner text and its label (`inner`)
  from the last part. Single-message MIAM ("T") is still unpacked in the browser.
- **Airbus maintenance XML** (`<RTR>…<IDCMS>`, label MA): `tkXml()` is a small tolerant reader without entities or DTDs, `tkCms()` shows the
  route, ATA chapter, effect, description, priority and time of each fault.

## Port calls and winter navigation on the ship layer (0.41)

`AisFeed._extras()` (only while the ship layer is wanted and the source is not "none"): `meri.digitraffic.fi/api/port-call/v2/visits`
every 15 min → `parse_visits()` keeps per vessel (IMO = `vesselId`, MMSI) the current visit (`Arrived`, no `atd`, ATA within
14 days) or else the earliest `Expected to Arrive` (ETA from −6 h to +14 days). `winter-navigation/v2/vessels` and `/dirways`
every 10 min → `parse_ice()`: icebreakers with their current activity (no `endTime`; LED/TOW/ESC/ASSIST/MOVE/STOP/TRANS/WAIT)
and the vessels they assist. `ship_list()` adds `port` and `ice`; `/api/ais` returns `dirways` (dashed lines on the map).

## Trains, driving conditions and road weather cameras (0.41)

`roadinfo.RoadInfo` (only on request: `/api/trains`, `/api/roadwx`, `/api/cams`; all requests carry `Digitraffic-User`):
- **Trains:** `rata.digitraffic.fi/api/v1/train-locations.geojson/latest` (cached 10 s) joined with metadata from the
  GraphQL endpoint `rata.digitraffic.fi/api/v2/graphql/graphql` (`currentlyRunningTrains`: type, category, commuter line,
  operator, first and last station; cached 5 min) by (train number, departure date). Shunting trains and positions older
  than 15 min are dropped; the app filters by distance from the given point (APRS map: map centre and visible radius,
  max 400 km; car view: 40 km).
- **Driving conditions:** `tie.digitraffic.fi/api/weather/v2/stations` (cached 24 h, state GATHERING) → the nearest of three
  stations within 40 km whose `/api/weather/v2/stations/{id}/data` (cached 5 min) has values. `summarize_wx()` picks ILMA,
  TIE_1, KELI_1, VAROITUS_1, KITKA1(_LUKU), KESKITUULI, MAKSIMITUULI, NÄKYVYYS_KM, precipitation; *slippery* = KELI_1 in
  {frost, snow, ice, slush} or VAROITUS_1 1–3 or friction < 0.4 or road ≤ 0 °C with a wet/moist/damp condition.
  Descriptions in Finnish for Finnish, otherwise in English.
- **Road weather cameras:** `tie.digitraffic.fi/api/weathercam/v1/stations` (cached 1 h); images
  `https://weathercam.digitraffic.fi/<presetId>.jpg` are loaded by the browser. APRS map: shown from zoom 8.
- **Sweden (0.48):** Trafikverket `Camera` (`road.infrastructure` 1.1, cached 1 h, grouped by `CameraGroup`) and
  `WeatherMeasurepoint` (`Road.WeatherInfo` 2.1, cached 5 min), both as nationwide lists so that no location is sent. `_trv()` tries
  the namespaces and versions in `TRV_CAMERA` / `TRV_WEATHER`, first with `INCLUDE` fields and then without, and remembers the
  working one; after a failure it waits 15 min. `near_country()` decides from rough boxes which services to ask; near the border both
  are asked and the nearest station wins. *Slippery* = ice or snow on the surface, grip < 0.4, or a wet road at ≤ 0 °C. Observations
  older than 3 h are ignored. Needs the build key `TRAFIKVERKET` (ready-made packages only).
- **Lithuania (0.49):** Via Lietuva `https://eismoinfo.lt/weather-conditions-service` (about 160 stations, nationwide, cached 5 min);
  same summary, *slippery* by the same rule. No cameras.

**Trip watch** (0.49, `bmmonitor/tripwatch.py`, config `trip`, `GET /api/trip`; UI `static/js/14-matkavahti.js`, section `#tripSec` on
the Services tab and `#carTrip` in the car view). Every 15 s `tick()` picks a position: the car view device (`POST /api/car/pos` with
`src: "ipad"`, course and speed), the app's GPS, or APRS packets of the followed call (empty = own calls; from the radio or APRS-IS).
`Track` keeps the course and speed from movements of at least 300 m; nothing is fetched when the station has not moved for 15 min.
"Ahead" is a sector along the course (accidents, closures and announcements: the chosen distance, ±1.5 km + 25 %; roadworks and limits: at most 15 km,
±1 km + 12 %), plus a corridor towards the optional destination. Traffic notices come from `Traffic.nationwide(cc)` for the countries at
the position and at points ahead (FI 3 min, SE 5 min, LT 10 min cache), warnings from `WarnAreas` with the country's source
(sea, coast, heat and forest fire warnings are left out), slippery roads from `RoadInfo.roadwx` a third of the way ahead. One alert per tick, most
important first, each key once (12 h traffic, 3 h warnings, 2 h slippery); radio messages (67 characters) at the minimum interval, via
`hub.announce(…, to=)` to the followed station if it is the user's own call, otherwise to the message recipients, respecting quiet hours except for red warnings.
Trip watch shows no repeaters: the RepeaterBook approval (app 180) rules out route, nearby, GPS-based and car view use
(`test_trip_has_no_repeater_data`).

## Weather warning areas on the APRS map (0.48)

`warnareas.WarnAreas.get(bbox)` behind `GET /api/warnareas?bbox=w,s,e,n`, fetched only while the layer is on (server cache 280 s).
It returns `warnings` (colour, event, time span, issue time, most severe first) and `areas` (name, indexes of warnings, polygons with
holes as `[lat, lon]`); areas with identical boundaries are merged. `bbox` in the reply tells which area the data covers (missing =
the whole country). Boundaries are simplified with Douglas–Peucker (`simplify`).
- **FMI:** polygons in the CAP feed; cancelled and expired warnings are dropped, traffic weather follows the service setting.
- **MeteoAlarm:** polygons in the feed (e.g. SE, NO, CH, UA) or area codes (`EMMA_ID`, `NUTS3`). Codes are resolved with MeteoAlarm's
  geocode and alias files (`gitlab.com/meteoalarm-pm-group/documents`, newest file by name). They are not bundled: the app downloads
  them once on the user's computer (about 31 MB), simplifies them to `meteoalarm_areas.json` (about 1 MB) in the config folder and
  checks for a newer file monthly. The alerts (`Warnings.check`) use the same file when no areas are chosen by hand and the feed has
  active warnings without polygons: `Geocodes.ready()` waits for the first download, `near_polys()` counts a point up to 1 km outside
  an area as a hit because the boundaries are simplified, and holes are excluded. Warnings whose area stays unknown are reported in
  `status.note` instead of being skipped silently. The terms require the national service's name (`MA_PROVIDER`), the issue time and a link.
- **NWS:** boundaries from NOAA's WWA MapServer (layer 1, `maxAllowableOffset` by the visible width), severity by `cap_id` from
  `api.weather.gov/alerts/active?severity=Extreme,Severe` (others are yellow).
- **ECCC:** `weather-alerts` with the visible area as `bbox`.

## CHIRP – radio programming, RepeaterBook (0.43)

`repeaterbook.RepeaterBook` – approved distributed app (RepeaterBook app ID 180, 21.12.2026). User-Agent: the approved value `MonitorForAmateurRadio/0.38 (OH2BEA; …)` (match mode prefix) followed by ` app/<version>`; errors come as `{"ok": false, "error_code", "message"}`. Terms enforced in code:
manual searches only (`POST /api/repeaterbook {action:"search", q}`), one region per search (`clean_query`, per
RepeaterBook 22.12.2026: outside North America the country is the region and `region` is ignored, so it is not sent;
United States needs `state_id` and is sent without `country`; Canada/Mexico need one narrowing field), results filtered
locally in the UI (text, band, FM only), no coordinates kept (`parse_results` drops Lat/Long), cache in memory only for 24 h (same query served
from it), one request at a time, ≥ 10 s apart, ≤ 20 per day; per-user `rbuapp_` token in `secret_store`
(`repeaterbook_token`), header `X-RB-App-Token`, User-Agent `MonitorForAmateurRadio/<version> (OH2BEA; …)`;
the whole body is read in a loop before parsing (`content.read(n)` returns only the available chunk), `Accept-Encoding:
gzip, deflate`; `allow_redirects=False` and 3xx = stop; 429 → Retry-After (default 60 s, doubling to 6 h); auth_* / ua_mismatch / 401 /
403 stop until the token changes; removing the token clears the cache. Endpoints `export.php` (United States, Canada,
Mexico: state_id, county, city, callsign, frequency) and `exportROW.php` (region, city, callsign, frequency).
`GET /api/tools/chirp.csv?rb=<ids>&ids=<sral ids>` builds one CHIRP CSV (analog FM only; split for cross-band,
NFM for 12.5 kHz) from cached RepeaterBook results and SRAL items. Errors are classified by `classify()`: token (auth_missing/invalid/inactive/revoked, 401) and ua (ua_mismatch) stop until the token is saved again; agreement (agreement_acceptance_required), scope (auth_scope_denied, *outside*/*geography*, e.g. response_geography_outside_agreement), limit (*limit*/*quota*) and other 403 only fail that search; `explain()` gives a plain message plus RepeaterBook's code and message. The UI shows "Data courtesy of RepeaterBook.com"
with a link next to the results. The `repeaterbook` config key is not included in settings backups.

## Top bar counters, BrandMeister status of repeaters (0.40)

`station.Counts24`: hourly buckets of RF→IS (`gate`), IS→RF (`_send_is_rf`, `_send_pos`) and fill-in digipeats
(`_digi_send`) for the last 24 h, saved to `station_counts.json` (at most once a minute and at shutdown) so a restart does
not reset them; `Station.snapshot()["c24"]`. The header badge `#gateBadge` shows them when the iGate or the fill-in
digipeater is on (hidden under 900 px); the car view link moved to the ⋯ menu.
DMR repeaters: `SralStations.refresh_bm()` fetches `automatic.sral.fi/api/bm-dmr-fi-status` (BrandMeister Finland's
currently connected devices) at most every 5 min, on request only; `sral.bm_match()` pairs SRAL DMR repeaters by callsign
(first word of the BM name) and frequency. `GET /api/tools/bm` adds `RepeaterMap.last_for(id)` – the latest traffic in
watched talkgroups via that device (ContextID), kept in `rpt_last.json` for 30 days.

## Car view (0.36)

- `GET /car` serves `index.html` with `manifest-car.webmanifest` (start_url `/car`); LAN: an unauthenticated `/car`
  redirects to `/login?next=car`, and the login page returns there. In the page `CAR` (path `/car` or `#car`) adds
  `body.carmode` and shows `#car`; `renderCar()` runs from `render()` and once a second.
- Talker: the newest `talkgroups[].active`, else `calls[0]`. Messages: `messaging.aprs_msgs` (dir `in`, not commands)
  and `data` entries with text whose `to_call` base is the user's (login, log call, watched bases). Read state and
  layout/speech/zoom in `localStorage` `bmm.car`; config `car` {replies (≤6, ≤67 chars), speak_msgs, speak_talkers}
  (`normalize_car`). Quick reply = `POST /api/aprs/send` to the sender (route rf if the message came by radio).
- Position: `navigator.geolocation.watchPosition` only in a secure context (LAN HTTPS), else `gpsPos()`, else home.
  Not sent to the server. Stations: `/api/aprsrx/stations?period=1h` and `/api/aprsrx/extra?layer=is` every 30 s.
  `navigator.wakeLock` keeps the screen on; speech via `speechSynthesis` after a user tap (iOS rule).

## Fill-in digipeater and QSL cards (0.36)

- `station.digi_path(path, mycall)`: first unused hop `WIDE1-1` at index 0 → `MYCALL*,WIDE1*,…`; first unused hop =
  own callsign → `MYCALL*`; max 8 digis. `Station.digi(p)` from `AprsRx.handle_frame` (after `gate`): config
  `aprsrx.digi` {enabled, delay 0/2/5/10 s, max_per_min 10/20/40}; amateur check `hamcall.check` + iGate block list
  (`_reject(..., way="digi")`); key (src, dest, info), not again within 30 s; viscous delay with `loop.call_later` —
  a copy of the same packet with any used hop heard on the same band cancels it; seen, waiting and rate limit are per target band.
  Targets from `TxRoutes.for_digi(band)` (below), transmitted with `AprsRx.transmit_on`. Status `snapshot()["digi"]`.
- `qslcard.py`: `qsos.card_sent`, `card_rcvd` (YYYYMMDD), `qsl_via`; ADIF export QSL_SENT/QSL_SDATE, QSL_RCVD/QSL_RDATE
  (export only, not to log services), QSL_VIA always; import maps them unless the record is a LoTW report (APP_LOTW_*).
  `select()` (unsent / all, time range, call prefix or `*` pattern, direct only), `group_labels()` (same call + via,
  rows per label from the label height), `labels_pdf()` — a minimal PDF 1.4 writer (Helvetica/Helvetica-Bold,
  WinAnsiEncoding, Flate streams) with A4 layouts in mm. `GET /api/log/cards`, `/api/log/cards.pdf`,
  `POST /api/log/cards/mark {ids, clear}`. Settings `log.cards` {layout, pse, footer, date_fmt, direct}. Awards accept
  `card` as a confirmation source (`card_rcvd`).

## Activation assistant (My activation)

- `actassist.py`: `RefDirectory` (config dir `act_directory.json`): POTA `GET api.pota.app/program/parks/<ISO cc>` for
  the country of the position and of home (`Countries.at`), WWFF `GET wwff.co/wwff-data/wwff_directory.csv` (streamed,
  max 80 MB; kept: active refs with coordinates as `[ref, name, lat, lon]`). Only on the user's request, each source at
  most once a day (`force` in tests). `nearby(lat, lon, km)` = bounding box + haversine, cached by rounded position.
- `activations.mine` = {pota, wwff, sota, start, mhz, mode, aprs, radius, obj} (`normalize_mine`); active = `start` and
  a reference. `QsoLog._activation_fill` sets `my_pota_ref/my_wwff_ref/my_sota_ref` (new columns; ADIF `MY_*_REF`
  import/export, CSV) and `my_grid` from GPS unless the form sent its own. `counts()`: POTA/SOTA distinct
  (call, band, mode) since UTC midnight, WWFF distinct in total; targets 10/44/4.
- API: `GET /api/activations/assist?radius=`, `POST …/assist/update`, `…/start` (also updates frequency/mode; `start`
  kept), `…/stop` (sends a killed object `_` if one was sent), `…/announce` → `Activations.announce()` (POTA + WWFF in one
  press; the 60 s gap applies to the press) and the APRS object `;REF______*DDHHMMz…/;comment` (symbol `/;`, comment
  ≤ 43 chars in whole words) via `Station._send` on the beacon route. Position: GPS, else the reference's point, else home.
  Demo mode sends nothing. SOTA summits are not downloaded (SOTA approval required).

## WSJT-X / JTDX / JS8Call / FreeDV (UDP)

Several programs may send to the same port; `WsjtxFeed.clients` keeps dial, mode and address per client id. JS8Call reports dial + offset in
Status, so the offset is subtracted; its decodes start with `CALL:`. FreeDV sends only logged contacts (DIGITALVOICE / FREEDV). QSO Logged (5)
and Logged ADIF (12) describe the same contact: 5 waits `ADIF_WAIT` for 12 and the two are merged, ADIF first. **Highlighting**
(`wsjtx.highlight`, off by default): Highlight Callsign (13) with the client's id and schema, at most 80 at a time,
cleared on band change, after 15 min, when the need goes away and when the setting is turned off. **Replying** (`wsjtx.reply`, off by default): the HF list offers it for a CQ decoded in the last 90 s on the
current dial frequency; `POST /api/wsjtx/reply {call, confirm: true}` sends Reply (4) with the decode echoed field by field and no modifiers,
then waits 3 s for a Status that names the station (`accepted`). Refused while WSJT-X is transmitting. `POST /api/wsjtx/halt` sends Halt Tx (8).
Nothing is sent without a click, and Free Text (9) and Configure (15) are not used.


- `bmmonitor/wsjtx.py`, config `wsjtx` (`enabled`, `port` 2237, `bind` 127.0.0.1, `multicast` "", `log`, `spots`).
  Listens only (no Reply/Halt/… messages are sent). Multicast: bind "" with SO_REUSEADDR/SO_REUSEPORT and
  IP_ADD_MEMBERSHIP, so GridTracker/JTAlert can share the stream.
- QDataStream big-endian: magic 0xADBCCBDA, schema, type, id; QByteArray utf8 (0xFFFFFFFF = null); QDateTime = Julian
  day (qint64) + ms (quint32) + timespec (quint8; 2 = + offset). Parsed: Heartbeat 0, Status 1, Decode 2, QSO Logged 5,
  Close 6, Logged ADIF 12; others ignored.
- 5 and 12 both arrive for one contact: `QsoLog.add_adif()` (via `qsl.record_to_qso` + `clean_import`) adds once (same
  call, band and start ±120 s), source `wsjtx`, queued to the services, not to PSK Reporter (WSJT-X reports itself).
- Decodes (not off-air): `sender_of()` picks the sender and 4-character locator (CQ …, "TO FROM GRID", "TO FROM report")
  and adds a `heard` spot (src `wsjtx`) to the Propagation feed when Propagation is on; without a locator the country
  from the prefix (`loc: false`). Own call is skipped. While WSJT-X decodes arrive (10 min), PSK Reporter MQTT spots
  received by the own call are skipped so the same reception is not counted twice.

## GPS receiver and SmartBeaconing

- `bmmonitor/gps.py`, config key `gps` (`enabled`, `source` serial/gpsd/tcp, `port`, `baud` 0 = auto, `host`,
  `tcp_port`, `update_home`, `home_km`). Not in the settings backup (machine-specific port). From the LAN `host`,
  `tcp_port` and `source` cannot be changed (address fields).
- Standard NMEA 0183 only, no vendor binary protocols: `nmea_fields()` requires a valid checksum; `Fix.feed()` reads
  RMC (position, speed, course), GGA (quality, satellites used, HDOP, altitude), GSA (2D/3D), GSV (satellites in view,
  per talker) and VTG from any talker (GP, GN, GL, GA, BD …). gpsd: `?WATCH={"enable":true,"json":true}`, TPV and SKY.
  A fix older than 10 s is not valid. Serial: pyserial in a thread, auto baud tries 9600, 4800, 38400, 115200, 19200,
  57600 (2.5 s each, first valid NMEA sentence wins); no data for 15 s → error and reconnect. A serial port used by a
  radio is refused. Repeated errors go through `logquiet`.
- `update_home`: when the fix is ≥ `home_km` from the home location, at most every 5 min, `update_config(services.location)`
  with the label `GPS <locator>`; services, activations and propagation then reconfigure as for a manual change.
- Beacon (`station.py`): `pos_source` home/gps. With GPS and no valid fix the beacon is not sent (error shown).
  `smart`: `smart_rate()` = slow interval (the beacon's own interval) below `sb_slow_speed`, `sb_fast_rate` at or above
  `sb_fast_speed`, else `sb_fast_rate · sb_fast_speed / speed`; `smart_turn()` triggers when the course change exceeds
  28° + 26 / speed(mph), at least 30 s after the previous beacon (HamHUD/TinyTrak defaults). While moving the packet
  carries `CSE/SPD` (knots) and `/A=` (feet); not with position ambiguity.
- Page: `gpsPos()` / `myPos()` (GPS, else home); APRS map: own arrow (`renderGpsMark`), ⌖ centre, 📏 measure
  (`measureAdd`, per-segment distance and bearing, total, back bearing for two points), and every popup on the APRS map
  gets a distance/bearing line from `myPos()` (`popupopen`, content string with one `.dbline`).

## Offline map (APRS map)

- **Build** (`.github/workflows/maps.yml`, scheduled quarterly on the 7th of Jan/Apr/Jul/Oct or run by hand; `tools/maps_build.py`): picks the latest
  Protomaps daily basemap (`build-metadata.protomaps.dev/builds.json`, `build.protomaps.com/<date>.pmtiles`, ODbL) and
  extracts with `go-pmtiles extract` one file per country to zoom 14 (`FI-z14.pmtiles`; region = Natural Earth country
  polygon from `static/countries.json` + `INCLUDE` territories such as Åland, buffered 0.15° to cover the coast) and the
  whole world to zoom 6 (`world-z6.pmtiles`). All ~230 countries (≈ 75 GB in total). Each file must stay under GitHub's
  2 GiB asset limit: a country measured (`--dry-run`) above 1.8 GB is bisected along its longer axis until every part
  fits (`US-1` … `US-n`, `part: {n, of}`; e.g. US, CA, RU, CN, DE, FR, BR). Continents run as a matrix (`CONTINENTS`,
  max 3 parallel; EU also builds the world file); each writes `maps-<continent>.json`, and the merge job combines them
  into `maps.json` (`format: 2`, `files[]: id, country, continent, part, file, size, sha256, maxzoom, bbox`; Russia's
  parts east of 60° E are listed under Asia). Everything goes to the release **maps** (prerelease, not latest; the tag
  does not start with `v`, so the updater and Release workflow ignore it). A full (all-continent) run builds into
  **maps-next** first and only when every continent succeeded deletes **maps** and re-tags maps-next as `maps`, so the
  app never sees a half-updated set; a partial run (subset of continents) updates **maps** in place.
- **App** (`bmmonitor/offlinemap.py`): `OfflineMaps` keeps files in `<config>/maps/` with `installed.json`; downloads
  resume from `<file>.part` with HTTP Range, are verified with SHA-256 and swapped in atomically (old build deleted). If the size or SHA-256 does not match, the
  list is fetched again and the file downloaded once more when its entry changed (the server's maps were updated).
  `world` is always downloaded first and deleted last. Own small PMTiles v3 reader on `mmap` (directory LRU cache,
  `pmtiles.tile` helpers). Routes: `GET /api/maps`, `POST /api/maps/refresh|download|cancel|delete` (local only,
  `lan.REMOTE_DENY`), `GET /vtiles/world/{z}/{x}/{y}.mvt` (z ≤ 6) and `/vtiles/detail/…` (z ≥ 7, first installed
  country whose bbox intersects the tile); gzip MVT is passed through with `Content-Encoding: gzip`, missing tiles 204.
  Config `map_base` = `online` / `offline` (not in settings backups: the maps are per machine). The main snapshot carries
  only a compact `maps` state (installed, job, updates); the full list comes from `GET /api/maps`. The settings list is
  grouped by continent (`<details>`, open where maps are installed or for the home country), searchable, and *Show*
  outlines a map's bbox on the APRS map.
- **Page**: every Leaflet map with a tile base registers with `baseRegister(name, map, {minZoom, maxZoom})` (APRS
  `aprs`, Propagation `prop`; the repeater map is a bundled Natural Earth choropleth and needs no tiles). When `map_base`
  is offline and the world map is installed, `baseSet()` loads MapLibre GL 5 (UMD),
  maplibre-gl-leaflet and `@protomaps/basemaps` lazily from `static/vendor/maplibre/` and adds `L.maplibreGL` with a
  style of two sources: `world` (maxzoom 6, all layers) under `detail` (minzoom 7, maxzoom 14, layers without
  background, ids prefixed `d_`), so the map continues coarsely outside the downloaded countries. Glyphs (Noto Sans,
  Latin/Cyrillic ranges) and sprites (light/dark) are bundled. Flavor follows the theme, labels the UI language
  (`nb` → `no`, `is` → `en`). `baseCheck()` rebuilds the layer of every registered map when mode, installed maps, theme, language or the tile
  server change; if MapLibre fails to load, the map falls back to network tiles until the state changes.
  OpenStreetMap's own tile server is never used for prefetching (tile usage policy).
- **Without a network (field use)**: the page loads nothing from outside the app (all scripts, styles, fonts and
  sprites are bundled). Background services keep retrying; `logquiet.fail()/ok()` writes a repeating connection error
  of the same source (APRS-IS, radios, PSKReporter, RBN, ADS-B, POTA/WWFF planned) to the log once and then at most
  hourly, and logs once when it recovers. APRS-IS backs off 15 s → 2 min and the BrandMeister socket 10 s → 2 min
  (`bm_retry_delay`). Help → troubleshooting has the topic *The map doesn't show without a network*.

Weather warning texts: `_clock`/`_span` format times by UI language (`i18n.WEEKDAY_SHORT`, `NOW_WORD`; Finnish keeps `14.30`,
others `14:30`). FMI alerts carry `fi-FI`, `sv-FI` and `en-GB` blocks with one identifier, so `parse_cap_feed(xml, lang)` picks
the block by UI language (other languages → English) and the warning is not repeated when the language changes.

**Sources by location:** `suggest_sources(cc)` maps the country of the home location (`act.countries.at`) to sources for
warnings, traffic, aurora and radiation. `POST /api/config {"services": {"auto_sources": true}}` (sent by the last wizard step)
runs `apply_sources()`, which never switches a service on. `source_by` records the origin: `auto` = suggested, `none` = no source
for the country, `user` = changed in settings. `user`, or an enabled service without the field (older installs), is never changed.

**Quiet hours (0.48):** `cfg.quiet = {enabled, from, to}`, local time of the computer, may cross midnight. During the period
`AlertLog.appendleft` adds `quiet: true` to alerts unless they are `urgent` (red weather warnings); the UI and Web Push skip
notifications and sound for them, and `MessagingHub.announce` logs messages as `hiljaiset tunnit` instead of sending (test
messages pass). `QuietHours.tick()` (every 15 s) adds one summary alert (service `quiet`) when the period ends; it is not sent to
the radio. Snapshot key `quiet` tells whether the period is on.

## Safe saving, recovery and backups (0.59)

`safefile.write_bytes()` writes to `<name>.tmp` in the same folder, calls `fsync` and swaps the file in with `os.replace`
(retries on Windows). All JSON state files are saved this way. `write_config()` also keeps the previous intact settings in
`config.json.bak`; secrets that are no longer in the new settings are blanked there (`secret_store.scrub`).
`load_config()` recovers a broken `config.json` from `.bak`, then from the newest backup, and keeps the broken file as
`config.broken-<time>.json`. A missing file means a fresh start. `backups.rescue_log()` runs `PRAGMA quick_check` on
`qso_log.sqlite` at startup and restores the newest intact backup; a broken `aprs_rx.sqlite` is set aside and started again.
What was done is stored in `cfg.rescued` and shown in `#recBar` until the user confirms (`op: "seen"`).

`backups.Backups` writes `backups/monitor-YYYYMMDD-HHMMSS.zip` (`info.json`, `config.json` without secrets,
`qso_log.sqlite` copied with the SQLite backup API, `log.adi`) once a day and before an update, only when the fingerprint of settings and
contacts has changed. `prune()` keeps the 7 newest and the newest of each month for 6 months. Downloads and the copy in the
user's own folder (`cfg.backup.dir`) have `settings.json` (same format as the manual export) instead of `config.json`.
`GET /api/backup`, `POST /api/backup` (`op`: make, log, settings, seen), `GET /api/backup/file`, `POST /api/backup/import`;
all in `lan.REMOTE_DENY`, and `backup.dir` is an address field that remote devices cannot change.

## Reception by direction (0.59)

`ranges.RangeStore` keeps one row per hour, source, 30° sector and station in `range.sqlite`: the longest distance and the time. The
station is a keyed hash, so neither identities nor positions are on disk. Rows belong to the home position (rounded to 0.01°).
Sources: `adsb` (own receiver, before the map radius filter), `msg` (ACARS/VDL2 positions), `ais` (own receiver); `aprs` is calculated
from `aprs_rx.sqlite` (`direct = 1`, no objects). ADS-B and AIS positions count only when the previous one supports them
(speed limit), and aircraft beyond the radio horizon of their altitude are dropped. Message positions are decoded in the browser:
`31-kuuluvuus.js` reads `GET /api/acars/fresh` once a minute and posts positions to `/api/acars/derived`; each message is
counted once (`AcarsFeed.derived`). `GET /api/range?src=&period=24h|7d|30d&radio=`.

**Antenna comparison (0.60):** `marks` in `range.sqlite` has the antenna changes (`src` empty = all receivers, `aprs:<radio>` = one
radio). `compare()` takes the hours between the previous and the next change, drops the hour of the change and hours with less than
45 minutes of listening (`rate.mins`), and picks the same number of hours per hour of day from both sides, nearest to the change first.
`fair` is false when there are no common hours; then all hours are shown with a note. `GET /api/range?…&mark=<id>` adds `cmp`;
`POST /api/range/mark` (`op`: add, del).

## Reception watch (0.60)

`rxwatch.RxWatch` counts messages per hour and receiver in `rate` (`hour, src, sig, n, fix, mins`), once a minute for receivers that are
listening. `sig` is the use of the dongle, so a change of use starts a new baseline. `fix` counts transmitters with a constant rate: AIS base
stations and aids to navigation, and VDL2 ground station GSIF frames. For `adsb`, `n` is aircraft-minutes. `judge()` compares the last two
hours with the previous 14 days, leaving out the newest 20 h: with the median of the fixed stations if they are heard steadily (10th percentile over half of the
median, at least 20 per hour), otherwise with all traffic at the same time of day (±1 h, at least 4 hours on 2 days). Low means under
40 % (fixed) or 35 % (traffic) and below the 10th percentile; it must hold for 20 min or 2 h. In a simulation of 24 months with 3 % of days at under half the
traffic, traffic-based alerts were wrong 0.2–0.7 times a month and fixed ones never; a fall to 10 % was noticed in 2–3 h. An antenna change also starts a new baseline.
Snapshot key `rxwatch`, setting `cfg.rxwatch.alert`.

## GPS interference summary (0.59)

`gpswatch.GpsWatch` uses only data the program already has. Aircraft: `nac_p` and `nic` from readsb-style JSON (version 2
transmitters, not MLAT or TIS-B); low means NACp < 8 or NIC < 7 (14 CFR 91.227). The share is `(low − 1) / all` with the limits
2 % and 10 % used by gpsjam.org, calculated from 10 aircraft up. An event is recorded when an aircraft that was good becomes low for at least 20 s.
Ships: AIS second field 62 or 63 after normal reports, or an impossible jump (two ships with one MMSI are dropped). Messages:
`fault()` and `clock_off()`; faults on the ground (Airbus flight phase 01, 02, 10) are ignored, wrong clocks and HFDL aircraft are shown but not
counted. Own receiver: the mean of the four strongest satellites from GSV or gpsd SKY drops 8 dB, or the fix is lost while stationary.
Everything is in memory for 24 h. `GET /api/gpswatch`, snapshot key `gpswatch`, setting `cfg.gpswatch.alert`.

## Settings backup and setup wizard

`GET /api/config/export` returns `{"app", "kind": "settings-backup", "format": 1, "version", "created", "config"}`.
`Monitor.backup()` drops the settings of this computer (`BACKUP_SKIP`) and blanks the secrets (`secret_store.scrub`). `POST /api/config/restore` (`Monitor.restore()`) strips the same fields
again, skips keys unknown to this version and an empty `language`, and applies each top-level key through
`update_config()` so the normal validation runs; per-key errors are returned in `failed` instead of aborting.
Both endpoints are in `lan.REMOTE_DENY` (own computer only).

The setup wizard (`#obBg`) opens on the first snapshot when `config.onboarded` is `false` and the page is served
from `127.0.0.1`/`localhost`. A config file written by an older version (no `onboarded` key) is treated as already
set up. The wizard saves each step with the ordinary `/api/config` calls (language, units, `devices.my_call`,
`services.location.text`, `talkgroups`, `hidden_tabs`) and sets `onboarded: true` when finished or closed.
Step 2 stores the chosen uses in `use_profiles` (`app.USE_PROFILES`: dmr, aprs, aprsrf, car, log, watch, winlink);
`OB_USE` maps them to tabs (Tools always on) and presets step 5. The talkgroup step is skipped when uses are chosen
and none is `dmr`. The last step (`obTodo()`) lists follow-up settings for the chosen uses, ticked when already done;
its buttons close the wizard, unhide the target's tab if needed and jump there with `docGo()`.

## Updates

`bmmonitor/updater.py` checks `api.github.com/repos/hannulma/monitor-for-amateur-radio/releases` once a day
(fallback: `releases.atom`, which has no API rate limit). Beta users get pre-releases, stable users only stable
ones. **What's new?**: `bmmonitor/static/changes.json` (newest first; `v`, `date`, `stable`, `new`/`fixed` lists of
`{fi, en}`) ships with the app; the page shows betas since the last stable entry, or the stable entry's summary. When an
update is available, the updater fetches the new tag's `changes.json` from `raw.githubusercontent.com` and keeps the
entries between the installed and new version (`update.changes`; a stable target shows only its summary). The release
workflow prepends the version's entry to the beta release notes (`tools/changes_md.py`). Installation downloads the
platform asset, verifies it against `SHA256SUMS.txt` and then:

| Install kind | How it is updated |
|---|---|
| Windows installer (`unins000.exe` next to the exe) | opens the new setup with `/UPDATE` (visible wizard: license, folder and task pages skipped); the user confirms and the `[Run]` entry for `IsUpdate` restarts the app |
| macOS `.app` (writable parent folder) | mounts the dmg, a helper script waits for the app to exit, swaps the bundle with `ditto` (rolls back on failure) and reopens it |
| Linux binary | a helper script swaps the binary and restarts it |
| Windows portable / pip | download link or `pip install --upgrade <wheel URL>` |

The restarted app gets `--wait-for-exit` and the original arguments, waits for the old instance to release the
port and binds the same port, so the open browser tab reconnects and reloads itself when it sees a new version.
Child processes are started without PyInstaller's `_PYI_*` variables (`PYINSTALLER_RESET_ENVIRONMENT=1`).
`BMM_RELEASES_API` overrides the releases URL for testing.

## Check-in nets

`bmmonitor/checkin.py`. Group-call events to the round's talkgroup (from the round's start) are collected per
callsign in arrival order; a new `SessionID` counts as a keyup and a keyup that starts while another station is
on the air is counted as overlapping. `ContextID` is the device: 6-digit IDs are repeaters, others hotspots;
`/v2/device/{id}` gives its callsign and city (the locator suffix is removed). Log entries carry a uid,
timestamp and operator so that numbering can later move to a shared service (Google Apps Script) for several
operators. State is kept in `checkin.json`; a finished round is written to `checkin/<date>_TG<tg>_kierros<n>.csv`.
API: `POST /api/checkin` (`start`, `stop`, `log`, `unlog`, `edit`, `copied`) and
`GET /api/checkin/export?fmt=tsv|csv&since=<nro>`.

## Windows build and antivirus false positives

The Windows app is a PyInstaller **one-folder** build (`MonitorForBrandMeister.exe` + `_internal\`) since
0.10.0b2: one-file builds unpack themselves into a temp folder at every start, which machine-learning
antivirus heuristics (e.g. Defender's `…!ml` detections) often flag. Updates open the installer visibly
instead of running it silently. The release job smoke-tests the built exe (`--diag` must connect to
BrandMeister). If the repository has a `VT_API_KEY` secret (a free VirusTotal API key), the Windows
installer and exe are uploaded to VirusTotal and the report links are shown in the job summary.

## Check-in Google Sheet

`sheets/Code.gs` is a container-bound Apps Script web app (execute as owner, access anyone; scopes
`spreadsheets.currentonly` and `script.container.ui`). The owner's sheet menu creates one-time pairing codes
(15 min); `op:"pair"` exchanges a code for a per-operator 256-bit key stored in Script Properties. Every other
request carries `call, ts, nonce, action, data, sig` with `sig = HMAC-SHA256(key, call\nts\nnonce\naction\ndata)`
(UTF-8); the script rejects unknown operators, timestamps off by more than 5 min, reused nonces (CacheService)
and more than 120 requests/min per operator. Actions: `hello`, `start` (finds `Kierros <round> …` or copies the
`LOGIPOHJA…` template), `log` (assigns NRO under a script lock, Oper = authenticated operator), `unlog`
(deletes the row and renumbers), `edit` (`via`, `kunta`, `info` only), `list`. Columns A–F only; a dropdown
on RPT/HOTSPOT sourced from another sheet (Toistimet-data) reuses an entry with the same text or repeater
callsign, otherwise appends the BrandMeister value to the list range (extending the range and the rule when
full). Values starting with `= + - @`
are written as text; every change is appended to the hidden `Check-in-tapahtumat` sheet.

The app (`bmmonitor/sheetsync.py`) posts with `allow_redirects=False` and fetches the 302 target with GET
(Apps Script's response pattern). The sheet is authoritative while connected: the app polls `list` every 5 s
and replaces its log with the sheet rows. The key is stored with `keyring` (Windows Credential Manager, macOS
Keychain; config file fallback). `node sheets/test/test.js` runs the script against simulated Google services
(`sheets/test/gas-mock.js`), which can also serve it over HTTP for end-to-end tests (`BMM_SHEET_TEST=1`).

**Signal path** (0.49, `bmmonitor/signalpath.py`, `GET /api/signal`; UI `static/js/13-signaalin-reitti.js`, section
`cfg-signal`). `build(mon)` collects the state the app already has into nodes (`side` in/out, `st` ok/warn/bad/wait, a
short reason `code`, rx/tx counters, `last_rx`/`last_tx`, `go` = settings target) and the app node's rows (iGate both ways,
digi, beacon). The browser polls it every 2 s only while the diagram is visible. Cards are HTML buttons; the links are SVG
paths drawn between the cards, one shared bus on the left edge below 700 px. A dot is animated per counter increase (at most 3
per poll and direction); with `prefers-reduced-motion` the link is only highlighted. New connections get 60 s after start-up
before they count as broken; a radio without packets for 15 min becomes a warning.

**Several radios** (0.50.0b2, `AprsRx._on_frame`, `dup_key`). With two or more links the same packet from another radio within 10 s
(`DUP_S`) is stored, gated, digipeated and fed to KISS clients once. The key is source, destination, path with used flags (everything
up to the last used hop counts as used) and the first line of the content in printable ASCII, because the bytes differ: over the air the
destination's C bit and a trailing CR are set, while a radio that prints text (`yaesu_rx`, `tnc2`) loses them. Copies via different
digipeaters have a different path and stay separate. A second identical frame from the *same* radio is a new transmission. `packets.radios` holds the radios that heard the packet as
`,id1,id2,` (NULL in older rows). `summary`, `cells` and `stations` take `radio=<id>` (`radio_cond`); unknown ids mean all. The map filter (`mode`, `via`,
`radio` → `heard_cond`) also applies to station trails and, since 0.51.0b3, to `/api/aprsrx/extra`: with a filter `gate` and `is` are empty, `wx`
and `obj` keep only what was received by radio that way (`packets.obj` = object name; older rows fall back to the object's last reception), and
without one a weather item whose newest report came from the network carries `rf` when the radio heard the station too. The browser hides an
APRS-IS station that another visible layer already shows (`renderExtra`), so own reception wins; network markers use the class `net`. `summary.radios`
(`_compare`, only with ≥ 2 enabled radios) gives packets, stations, farthest direct station and stations only that radio heard, counted from the
moment every radio has heard something.

**Which radio transmits** (0.50.0b3, `bmmonitor/txroute.py`, `AprsRx.routes`). Each radio has `band` vhf (default) / uhf / hf / sat; no frequencies
are hard-coded except the satellite one: `band(rid)` is `sat` while radio control reports 145.825 MHz ± 10 kHz. Radios on the same band share a channel and
one of them transmits (`link(band)` = first connected in list order). `aprsrx.bands[band]` {beacon, msg, path, digi_to} with `null`/missing = default:
beacon on the main band only, messages everywhere but satellite, common path (satellite `ARISS`), digipeat on the same band (satellite: none).
`aprsrx.main_band` "" = band of the first TX radio.
- `for_message(to)`: band where the recipient was last heard (24 h) if messages are allowed there, else the main band. `for_gate(to)` (IS→RF): the
  same but never satellite; stations heard only via satellite are not "heard locally" for the iGate. Packets heard on the satellite band are gated
  with `qAO`. `for_beacon()`: chosen bands; never on a terrestrial radio that is momentarily tuned to the satellite frequency.
- Digipeating from satellite (`sat_digi_path`, only if chosen; never to satellite): `SGATE` or own call as the next hop → replaced, the rest kept;
  otherwise a satellite-relayed packet gets `MYCALL*` appended and unused hops dropped, so it is heard only locally. A ground station heard directly
  (unused `ARISS`) is not repeated.
- A packet heard on two bands within 10 s is stored once, but the digipeater sees it on both (`AprsRx._heard_also`).
- **Own packets and the iGate:** position and status packets of own stations wait `OWN_GATE_WAIT` (8 s) in `Station._hold_own`. If another iGate's copy
  arrives from APRS-IS meanwhile (or the beacon also went straight to APRS-IS), the own copy is not sent. Messages are never delayed.
- UI: radio field *Use* and the card `#bandCard` (*Transmission by band*), shown only with two or more bands or a satellite radio.

**Am I heard?** (0.50, `bmmonitor/heardme.py`, `GET /api/heardme[?period=24h|7d]`; UI `static/js/15-kuulunko-mina.js`, section
`cfg-heard`). Own calls = base calls of the log call, the APRS-IS login and the beacon call. Nothing is transmitted and no new
service is used. One APRS transmission is one event: copies with the same destination and printable ASCII content within 120 s are merged.
- Sources: `AprsRx.note_tx` (sent by the app, or by a KISS client through it), `handle_frame` (own packet repeated by a digipeater or heard
  directly), `Station.gate` (own iGate; the server does not echo it back), `Station._send` and the message copy (`on_net`: also sent straight
  to APRS-IS) and `AprsClient._handle_line` (own packet with `qAR`, `qAr`, `qAO`, `qAo` or `qAS`; the call after it is the iGate). Packets with
  `TCPIP*`/`TCPXX*` say nothing about radio. `APBM*` destinations and `DMR*` in the path are DMR positions gated by BrandMeister and go to the
  DMR part.
- `digis_of(path)`: digipeater calls in order without the aliases they consumed; a first `?` = the first digipeater did not insert its call. The
  first one (or an iGate with no digipeater before it) heard the station *directly*. Own calls never count as proof of being heard.
- Per station: `ok` (heard in one of the last 3), `lately` (heard earlier, last 3 unknown), `none`, `self` (only own receiver/iGate), `wait`
  (transmitted < 60 s ago). `hints` explain why information may be missing (`both`, `owngate`, `nopath`, `nois`, `noradio`, `anon`).
- Positions of digipeaters and iGates: from the app's own APRS database, then `b/CALL/…` in the APRS-IS filter for at most 8 calls heard
  in the last 24 h whose position is unknown.
- DMR: BrandMeister sessions whose `SourceCall` is own; RSSI/BER/loss as in `signal_info`, missing values from a connected openSPOT (call from
  the modem within 10 s). Quality: poor = BER > 5 % or loss > 10 %, fair = BER > 2 % or loss > 3 %.
- HF: `PropFeed.spots` with own call as sender (6 h, in memory).
- Kept 7 days in `heardme.json` in the settings folder (written at most once a minute). The browser polls every 5 s only while the section is visible.

**Installation check** (`bmmonitor/doctor.py`, `GET /api/doctor[?force=1]`; UI `doctorItems()`/`renderDoctor()` in the App
tab, section `cfg-doctor`). The backend covers what the browser cannot see: OS password store (`secret_store.available`),
settings folder writable, free disk (< 500 MB note, < 100 MB problem), Direwolf binary when a `dw_audio` radio is enabled,
Pat found/responding, `rigctld` when any rig (APRS radio, control-only radio or Winlink) is of kind `start` (`_no_rigctld`, one item) and
Winlink per-rig errors (the UI adds the APRS radios' rig state; `go: "radio:<id>"` opens that radio's card), and the clock offset from
SNTP (`pool.ntp.org`, then `time.cloudflare.com`, UDP 123; RFC 4330 offset) or, when NTP is blocked, the median of
three HTTP `Date` headers (api.github.com, api.brandmeister.network, api.open-meteo.com) – a single server's Date can
itself be seconds off (seen with github.com, 0.45.0b2). For HTTP the first `HEAD` opens the connection (DNS/TCP/TLS are
excluded) and three timed `HEAD`s follow; `estimate_offset` intersects the intervals [t0 − srv − 1, t1 − srv] (Date is
truncated to the second) and returns 0 if 0 lies inside, else the nearest bound (conservative). Cached 10 min; > 2 s
note, > 10 s problem; also serves as the internet check. Items are `{id, area, ok: true|false|null, t, fix, go, p}` with Finnish keys and
`{x}` params so the UI translates them with `T()`. The UI adds snapshot-based checks (callsign, home location, BM link,
API key with device monitoring, update, APRS-IS/passcode, radios incl. packets heard after 15 min and Direwolf audio
level, KISS server, beacon/iGate errors, Winlink radio/gateway/eventlog, log services, WSJT-X, GPS, openSPOT, AIS/ADS-B,
ACARS sources, service and feed errors). Connection checks wait ~1 min after start. Disabled features are skipped.
The App tab shows a red badge with the number of problems (`ok: false`). The support package includes the backend
items (`info.json` → `doctor`).

**UI source layout** (0.44.0b3): the former inline main script is split along its section comments into
`static/js/00-alku.js` … `14-matkavahti.js` and the styles into `static/app.css`. `GET /static/app.js` (route
before the static handler) concatenates the parts in file-name order (`webui.app_js`, cached until a part's mtime/size
changes, each part prefixed with `/* ---- js/<name> ---- */`), so the browser still runs one classic script: function
hoisting and shared top-level `const`/`let` behave exactly as before and no build step is needed. New parts must keep
the numeric prefix order (load order matters for top-level statements). `index()` adds `?v=<version>` to both tags and
`no_stale_page` sends `Cache-Control: no-cache`. Tests use `webui.inline_html()`, which reassembles the page into one
string (byte-identical to the pre-split file at the time of the split).

**State updates as deltas** (0.45.0b1): `broadcast_loop` turns each snapshot into per-key JSON once
(`snapshot_parts`) and `snapshot_message(parts, prev)` builds each client's message: the first one (also on `/ws`
connect) is the full state; later ones are `{"type":"delta","now":…, <changed keys>}` with only the top-level keys whose
JSON differs from what that client was last sent (`mon.ws_sent[ws]`); no change → nothing sent. The browser
(`onSnapshot`) `Object.assign`s a delta into `S`. HTTP polling (`/api/snapshot`) still returns the full state. Local
writes to `S.config.*` after a successful save stay until the server's config changes. `render()` returns early while
`document.hidden` (not in the car view) and runs on `visibilitychange`; alert handling (`handleAlerts`) is not part of
`render()` and keeps running. The talkgroup table is rewritten only when its HTML changes.

**Relay attribution** (`heard_via`, 0.45.0b3): the relay is the last used path element, except when that element is an
exhausted alias (alias without SSID, e.g. `WIDE2`, `TRACE1`) directly preceded by a used non-alias callsign – a tracing
digi inserts its call before the alias it used up (`WIDE1*,OH2RDK-7*,WIDE2*` → OH2RDK-7). A bare `WIDE2*`/`WIDE1*` stays
as the alias (non-tracing digi, relay unknown). Stored packets are re-attributed once from their saved path
(`AprsRx._fix_alias_via`, guarded by `PRAGMA user_version` 1).

