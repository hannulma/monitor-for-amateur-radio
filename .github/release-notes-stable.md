**Vakaa versio 0.40.0.** Uusi openSPOT-työkalu (SharkRF openSPOT, openSPOT2, openSPOT3), DMR-toistimien BrandMeister-tila toistinlistassa ja yläpalkin iGate- ja toistolaskurit. Alla myös 0.39- ja 0.38-sarjan uudistukset.
*Stable release 0.40.0 – a new openSPOT tool (SharkRF openSPOT, openSPOT2, openSPOT3), BrandMeister status of DMR repeaters in the repeater list and iGate and digipeater counters in the top bar. The 0.39 and 0.38 series features are listed below.*

### Uutta 0.40.0:ssa / New in 0.40.0

- **openSPOT-hotspotit** (Työkalut): laitteen tila (yhteystapa, puheryhmä tai reflektori, RSSI, akku, Wi-Fi), puheluloki kutsuineen ja talker aliaksineen, pikakutsu puheryhmään, asetusprofiilin vaihto, DMR-tekstiviestit ja aktiivisen profiilin varmuuskopio. Laite lisätään osoitteella ja web-liittymän salasanalla; laitteen pitää olla samassa lähiverkossa.
  *openSPOT hotspots (Tools): device status (connector, talkgroup or reflector, RSSI, battery, Wi-Fi), call log with callsigns and talker alias, quick call to a talkgroup, configuration profile change, DMR text messages and a backup of the active profile. Add the device with its address and web interface password; it must be on the same local network.*
- **BrandMeister-tila toistinlistassa:** DMR-toistimen kohdalla näkyy, onko se nyt yhteydessä BrandMeisteriin (BrandMeister Suomen laitelista SRALin kautta) ja milloin sen kautta on viimeksi ollut liikennettä seuraamissasi puheryhmissä. Sama merkki autonäkymän lähimmissä toistimissa.
  *BrandMeister status in the repeater list: each DMR repeater shows whether it is connected to BrandMeister right now (BrandMeister Finland device list via SRAL) and when it last carried traffic in your watched talkgroups. The same mark appears for the nearest repeaters in the car view.*
- **Yläpalkki:** iGaten ja täydentävän toiston laskurit viimeisen 24 tunnin ajalta (↑ radiosta verkkoon, ↓ verkosta radioon, toistetut); laskurit säilyvät uudelleenkäynnistyksen yli. Autonäkymä-linkki on ⋯-valikossa.
  *Top bar: iGate and fill-in digipeater counters for the last 24 hours (↑ radio to network, ↓ network to radio, repeated); the counters survive a restart. The car view link is in the ⋯ menu.*
- **APRS-digikattavuus** siirtyi Työkaluista APRS-välilehdelle, juuri ennen asetuksia.
  *APRS digipeater coverage moved from Tools to the APRS tab, just above the settings.*

### Uutta 0.39.0:ssa / New in 0.39.0

- **Autonäkymä:** APRS-IS-asemat auton ympäriltä (30 km; Asetukset → Autonäkymä). APRS-IS-suodatin seuraa auton sijaintia.
  *Car view: APRS-IS stations around the car (30 km; Settings → Car view). The APRS-IS filter follows the car's position.*
- **HF-packet 300 bd** ohjelman omalla Direwolfilla: seitsemän rinnakkaista demodulaattoria sietää SSB:n virhevirityksen; asetuksissa HF-ohje.
  *HF packet 300 bd with the app's own Direwolf: seven parallel demodulators tolerate SSB mistuning; HF guidance in the settings.*
- **TNC-2-tekstitila** (vanhemmat Kenwoodit): lähetys UNPROTO- ja CONV-käskyillä (kokeellinen, valinnainen).
  *TNC-2 text mode (older Kenwoods): transmitting with UNPROTO and CONV (experimental, optional).*
- **iGate** aprsc:n IGATE-HINTS-ohjeen ja aprs-is.net:n IGateDetails-määrittelyn mukaiseksi: paketit välitetään tavuina muuttamatta, kaksoiskappaleet suodattaa APRS-IS, kolmannen osapuolen paketeista välitetään sisempi paketti, yhteyskatkon jälkeen ei lähetetä myöhästyneitä paketteja ja vain vastaanottava iGate merkitsee paketit qAO:lla.
  *iGate per aprsc's IGATE-HINTS and aprs-is.net IGateDetails: packets are forwarded as bytes unchanged, APRS-IS filters duplicates, the inner packet of third-party packets is gated, no delayed packets after an outage, and a receive-only iGate marks packets with qAO.*
- **iGate verkko → radio:** viestiä ei välitetä, jos lähettäjä on itse kuultu radiolla tai otsikossa on TCPXX; qAO- ja qAS-asemia ei enää tulkita APRS-IS-asemiksi, joten niille meneviä viestejä ei jätetä turhaan välittämättä. Viestin teksti lähtee radioon muuttamatta.
  *iGate network → radio: a message is not gated if the sender itself has been heard on the radio or the header has TCPXX; qAO and qAS stations are no longer treated as APRS-IS stations, so messages to them are not held back. The message text goes to the radio unchanged.*

### Korjattu 0.38.1:ssä / Fixed in 0.38.1

- APRS → Asetukset → iGate ja toisto: listat *Hylätty … pakettia*, *Radioon välitetyt* ja *Toistetut* sulkeutuivat heti avaamisen jälkeen. Nyt avattu lista pysyy auki, ja pitkä lista vierittyy.
  *APRS → Settings → iGate and digipeating: the lists Rejected … packets, Sent to radio and Repeated closed right after opening. An opened list now stays open, and a long list scrolls.*
- Asetussivujen i-painike: ohje näkyy nyt kortin kohdalla ohjepalstassa. Pitkissä ryhmissä (esim. APRS → Radio ja yhteydet) alempien korttien ohje jäi palstan yläreunaan näkymättömiin.
  *Settings pages' i button: the help now appears next to the card in the help column. In long groups (e.g. APRS → Radio and connections) the help for lower cards stayed out of sight at the top of the column.*
- iGate verkko → radio: laskurit ja Hylätty-lista koskevat nyt vain radiolla kuultuihin asemiin meneviä viestejä (aiemmin mukana mm. tiedotteet ja palveluviestit).
  *iGate network → radio: the counters and the Rejected list now cover only messages to stations heard on the radio (previously bulletins and service messages were included).*
- Ohjelman oma asema (majakka, täydentävä toisto, iGate) ei enää näy hiljaisena eikä aiheuta hiljaisuushälytystä digiseurannassa.
  *The app's own station (beacon, fill-in digipeater, iGate) no longer shows as silent or raises a silence alert in digipeater monitoring.*

### Uutta 0.36–0.38-sarjoissa / New in the 0.36–0.38 series

- **Autonäkymä** (linkki yläpalkissa, /car) iPadille tai puhelimelle: kartta laitteen sijainnilla, äänessä oleva asema ja viimeisimmät puhujat, omat viestit, Lue ääneen ja Pikavastaus. Kartalle valinnaisesti tieliikennetiedotteet, lentokoneet, laivat ja lähimmät toistimet; tieliikennehälytys on linkki tapahtumapaikkaan; viestejä voi piilottaa; valinnaisesti myös kaikille osoitetut viestit (CQ, QST, ALL); tekstien ja osioiden koko valittavissa.
  *Car view (link in the top bar, /car) for iPad or phone: map with the device position, the station talking now and recent talkers, your messages, Read aloud and Quick reply. Optionally road traffic, aircraft, ships and the nearest repeaters on the map; a road traffic alert links to its location; messages can be hidden; optionally also messages to everyone (CQ, QST, ALL); selectable size of text and sections.*
- **Työkalut-välilehti:** Suomen toistimet ja majakat SRALin avoimesta luettelosta (suodattimet, lista etäisyyden mukaan, kartta, CHIRP-tiedosto), näköyhteys toistimelle maastoprofiilina, APRS-digikattavuus, lokaattorilaskin ja muuntimet (teho, signaalitaso ja S-yksiköt, SWR, aallonpituus ja antennimitat).
  *Tools tab: Finnish repeaters and beacons from SRAL's open list (filters, list by distance, map, CHIRP file), line of sight to a repeater as a terrain profile, APRS digipeater coverage, locator calculator and converters (power, signal level and S units, SWR, wavelength and antenna lengths).*
- Toistimet ja majakat APRS-kartan tasona ja majakat Radiosään kartalla (kuultu PSK Reporterissa tai RBN:ssä).
  *Repeaters and beacons as an APRS map layer, and beacons on the Propagation map (heard in PSK Reporter or RBN).*
- Tieliikennetiedotteet APRS-kartalle (taso Tieliikenne, Suomi).
  *Road traffic announcements on the APRS map (Road traffic layer, Finland).*
- QSL-kortit (Lokit → QSL-kortit): tulostettavat tarrat A4-tarra-arkeille, kortti lähetetty/saatu ja QSL via, korttivahvistukset diplomeihin.
  *QSL cards (Logs → QSL cards): printable labels for A4 label sheets, card sent/received and QSL via, card confirmations for awards.*
- Täydentävä toisto (fill-in-digipiitteri) omalle asemalle, samalla radioamatöörikutsujen tarkistuksella kuin iGatessa.
  *Fill-in digipeating for your own station, with the same amateur callsign check as the iGate.*
- Uudistetut asetussivut kaikilla välilehdillä: ryhmät vasemmalla tilariveineen, kortit kytkimineen, ohjeet sivupalstassa ja automaattinen tallennus.
  *Redesigned settings pages on all tabs: groups on the left with status lines, cards with switches, help in a side column and automatic saving.*

### Korjattu / Fixed

- APRS-tiedotteet, joiden vastaanottaja poikkeaa standardista (esim. BLND-RPT4), menevät tiedotetaululle eivätkä viestilistaan.
  *APRS bulletins with non-standard addressees (e.g. BLND-RPT4) go to the bulletin board, not the message list.*
- Ohjeiden asetuspolut päivitetty uusiin asetusryhmiin; autonäkymän tekstikorjauksia ja käännöksiä.
  *Help paths updated to the new settings groups; car view wording and translation fixes.*

### Tietolähteet / Data

Map data © OpenStreetMap contributors (ODbL), basemap [Protomaps](https://protomaps.com). DXCC entity list from [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json) (Apache-2.0). Repeaters and beacons: [SRAL automatic.sral.fi](https://automatic.sral.fi/). Road traffic: Fintraffic Digitraffic (CC BY 4.0). Terrain elevations: [Open-Meteo](https://open-meteo.com) (Copernicus DEM).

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
