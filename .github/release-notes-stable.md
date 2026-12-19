**Vakaa versio 0.38.1.** Korjauksia 0.38.0:aan: asetussivujen ohjeet, iGaten listat ja laskurit sekä oman aseman seuranta. Alla 0.38.0:n uudistukset.
*Stable release 0.38.1 – fixes for 0.38.0: settings help, iGate lists and counters, and monitoring of your own station. Below, what's new in 0.38.0.*

### Korjattu 0.38.1:ssä / Fixed in 0.38.1

- APRS → Asetukset → iGate ja toisto: listat *Hylätty … pakettia*, *Radioon välitetyt* ja *Toistetut* sulkeutuivat heti avaamisen jälkeen. Nyt avattu lista pysyy auki, ja pitkä lista vierittyy.
  *APRS → Settings → iGate and digipeating: the lists Rejected … packets, Sent to radio and Repeated closed right after opening. An opened list now stays open, and a long list scrolls.*
- Asetussivujen i-painike: ohje näkyy nyt kortin kohdalla ohjepalstassa. Pitkissä ryhmissä (esim. APRS → Radio ja yhteydet) alempien korttien ohje jäi palstan yläreunaan näkymättömiin.
  *Settings pages' i button: the help now appears next to the card in the help column. In long groups (e.g. APRS → Radio and connections) the help for lower cards stayed out of sight at the top of the column.*
- iGate verkko → radio: laskurit ja Hylätty-lista koskevat nyt vain radiolla kuultuihin asemiin meneviä viestejä (aiemmin mukana mm. tiedotteet ja palveluviestit).
  *iGate network → radio: the counters and the Rejected list now cover only messages to stations heard on the radio (previously bulletins and service messages were included).*
- Ohjelman oma asema (majakka, täydentävä toisto, iGate) ei enää näy hiljaisena eikä aiheuta hiljaisuushälytystä digiseurannassa.
  *The app's own station (beacon, fill-in digipeater, iGate) no longer shows as silent or raises a silence alert in digipeater monitoring.*

### Uutta 0.35.0:n jälkeen / New since 0.35.0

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
