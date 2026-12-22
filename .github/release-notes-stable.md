**Vakaa versio 0.43.0.** Uusi CHIRP-osio radion ohjelmointiin: toistimet RepeaterBookista omalla RepeaterBook-tunnuksellasi ja Suomen toistimet SRALin luettelosta. Alla myös 0.40–0.42-sarjojen uudistukset.
*Stable release 0.43.0 – a new CHIRP section for radio programming: repeaters from RepeaterBook with your own RepeaterBook token and Finnish repeaters from the SRAL list. The 0.40–0.42 series features are listed below.*

### Uutta 0.43.0:ssa / New in 0.43.0

- **CHIRP – radion ohjelmointi** (Työkalut → CHIRP): hae toistimet RepeaterBookista valitsemaltasi alueelta (Pohjois-Amerikan ulkopuolella koko maa, rajaus paikkakunnalla, kutsulla tai taajuudella; Yhdysvalloissa osavaltio kerrallaan), suodata tulokset (teksti, bandi, vain FM), merkitse kanavat ja tee CHIRP-tiedosto oman radiosi ohjelmointiin. Tarvitset oman RepeaterBook-tunnuksen (ohje ohjelmassa). Tiedot: Data courtesy of [RepeaterBook.com](https://www.repeaterbook.com).
  *CHIRP – radio programming (Tools → CHIRP): search repeaters from RepeaterBook in the area you choose (outside North America the whole country, narrowed by city, callsign or frequency; in the United States one state at a time), filter the results (text, band, FM only), select channels and make a CHIRP file for programming your own radio. You need your own RepeaterBook token (instructions in the app). Data courtesy of [RepeaterBook.com](https://www.repeaterbook.com).*
- **Suomen toistimet SRALin luettelosta** samaan CHIRP-tiedostoon lisävalintana; toistinlistan CHIRP-painike lisää suodatetun listan FM-asemat valintoihin.
  *Finnish repeaters from the SRAL list in the same CHIRP file as an option; the repeater list's CHIRP button adds the filtered FM stations to the selection.*
- **Korjattu:** ylärivin ⋯-valikko toimii iPadilla.
  *Fixed: the top bar ⋯ menu works on the iPad.*

### Uutta 0.42.0:ssa / New in 0.42.0

- **openSPOT3** (Työkalut → openSPOT): APRS-viestit laitteen oman APRS-yhteyden kautta, POCSAG-hakulaiteviestit laitteen omalla lähettimellä (jono ja DAPNET-yhteyden tila) ja varmuuskopion palautus muuhun kuin käytössä olevaan profiiliin.
  *openSPOT3 (Tools → openSPOT): APRS messages through the device's own APRS connection, POCSAG pager messages with the device's own transmitter (queue and DAPNET connection state) and restoring a backup to a profile other than the one in use.*
- **openSPOTin viestit APRS-välilehdellä:** APRS-viestit ja DMR-tekstiviestit näkyvät viestilistassa, ja niihin voi vastata saman laitteen kautta (*Lähetystapa*). Autonäkymässä näkyy hotspotin tila.
  *openSPOT messages in the APRS tab: APRS messages and DMR text messages appear in the message list and you can reply through the same device (Send via). The car view shows the hotspot status.*
- **DAPNET:** hakulaiteviesti DAPNET-verkon lähettimiltä omilla DAPNET-tunnuksillasi.
  *DAPNET: a pager message from DAPNET network transmitters with your own DAPNET credentials.*
- **Lentokoneiden viestit (ACARS/VDL2/HFDL)** Valvonta-välilehdellä omalta SDR-vastaanottimelta (acarsdec, dumpvdl2, vdlm2dec tai ACARS Hubin acars_router). Koneen viimeisimmät viestit näkyvät myös lentokonekortissa. Viestit pysyvät vain ohjelmassa.
  *Aircraft messages (ACARS/VDL2/HFDL) in the Monitoring tab from your own SDR receiver (acarsdec, dumpvdl2, vdlm2dec or ACARS Hub's acars_router). An aircraft's latest messages also appear in its card. Messages stay in the app only.*

### Uutta 0.41-sarjassa / New in the 0.41 series

- **Junat (Suomi)** APRS-kartan tasona ja autonäkymässä: liikkeellä olevat junat tunnuksineen, lähtö- ja määräasema, nopeus.
  *Trains (Finland) as an APRS map layer and in the car view: running trains with labels, origin and destination, speed.*
- **Ajokeli autonäkymään** lähimmältä tiesääasemalta: ilman ja tienpinnan lämpötila, keli, tuuli ja näkyvyys; liukkaudesta varoitus myös puheena. **Kelikamerat** kartalle.
  *Driving conditions in the car view from the nearest road weather station: air and road surface temperature, road condition, wind and visibility; a slippery road warning, also spoken. Road weather cameras on the map.*
- **Laivat:** satamakäynnit (satamassa / saapuu) ja talvella jäänmurtajat ja avustusreitit.
  *Ships: port calls (in port / arriving) and in winter icebreakers and their routes.*
- Tieliikennetiedotteet haetaan Digitrafficin uudesta v2-rajapinnasta (v1 poistuu huhtikuussa 2027).
  *Road traffic announcements come from Digitraffic's new v2 API (v1 is removed in April 2027).*

### Uutta 0.40.0:ssa / New in 0.40.0

- **openSPOT-hotspotit** (Työkalut): laitteen tila (yhteystapa, puheryhmä tai reflektori, RSSI, akku, Wi-Fi), puheluloki kutsuineen ja talker aliaksineen, pikakutsu puheryhmään, asetusprofiilin vaihto, DMR-tekstiviestit ja aktiivisen profiilin varmuuskopio. Laite lisätään osoitteella ja web-liittymän salasanalla; laitteen pitää olla samassa lähiverkossa.
  *openSPOT hotspots (Tools): device status (connector, talkgroup or reflector, RSSI, battery, Wi-Fi), call log with callsigns and talker alias, quick call to a talkgroup, configuration profile change, DMR text messages and a backup of the active profile. Add the device with its address and web interface password; it must be on the same local network.*
- **BrandMeister-tila toistinlistassa:** DMR-toistimen kohdalla näkyy, onko se nyt yhteydessä BrandMeisteriin (BrandMeister Suomen laitelista SRALin kautta) ja milloin sen kautta on viimeksi ollut liikennettä seuraamissasi puheryhmissä. Sama merkki autonäkymän lähimmissä toistimissa.
  *BrandMeister status in the repeater list: each DMR repeater shows whether it is connected to BrandMeister right now (BrandMeister Finland device list via SRAL) and when it last carried traffic in your watched talkgroups. The same mark appears for the nearest repeaters in the car view.*
- **Yläpalkki:** iGaten ja täydentävän toiston laskurit viimeisen 24 tunnin ajalta (↑ radiosta verkkoon, ↓ verkosta radioon, toistetut); laskurit säilyvät uudelleenkäynnistyksen yli. Autonäkymä-linkki on ⋯-valikossa.
  *Top bar: iGate and fill-in digipeater counters for the last 24 hours (↑ radio to network, ↓ network to radio, repeated); the counters survive a restart. The car view link is in the ⋯ menu.*
- **APRS-digikattavuus** siirtyi Työkaluista APRS-välilehdelle, juuri ennen asetuksia.
  *APRS digipeater coverage moved from Tools to the APRS tab, just above the settings.*

### Tietolähteet / Data

Map data © OpenStreetMap contributors (ODbL), basemap [Protomaps](https://protomaps.com). DXCC entity list from [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json) (Apache-2.0). Repeaters and beacons: [SRAL automatic.sral.fi](https://automatic.sral.fi/). Road traffic, trains, road weather, weather cameras, ports and winter navigation: Fintraffic Digitraffic (CC BY 4.0). Terrain elevations: [Open-Meteo](https://open-meteo.com) (Copernicus DEM).

### Lataa / Download

| Käyttöjärjestelmä / OS | Tiedosto / File |
|---|---|
| Windows 10/11 – asennusohjelma / installer | `MonitorForBrandMeister-*-windows-setup.exe` |
| Windows – ilman asennusta / portable | `MonitorForBrandMeister-*-windows-portable.zip` |
| macOS 11+ (Intel ja Apple Silicon M1–M4 / *Intel and Apple Silicon*) | `MonitorForBrandMeister-*-macos-universal.dmg` |
| Linux x86_64 | `MonitorForBrandMeister-*-linux-x86_64.tar.gz` |
| Python (pip) | `monitor_for_brandmeister-*.whl` |

Ohjelma päivittyy automaattisesti, jos päivitysten tarkistus on päällä (Ohjelma → Versio ja päivitykset).
*The app updates itself if update checks are on (App → Version and updates).*

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
