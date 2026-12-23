**Vakaa versio 0.45.0.** Korjaus- ja suorituskykyversio: kevyemmät päivitykset, luotettava kellon tarkistus ja oikeat välittäjät digipiitterilistassa. Alla myös 0.42–0.44-sarjojen uudistukset.
*Stable release 0.45.0 – a fix and performance release: lighter updates, a reliable clock check and correct relays in the digipeater list. The 0.42–0.44 series features are listed below.*

### Uutta 0.45.0:ssa / New in 0.45.0

- **Kevyemmät päivitykset:** ohjelma lähettää selaimelle ensin koko tilan ja sen jälkeen vain muuttuneet osat (demossa noin kymmenesosa aiemmasta), ja piilossa olevaa ikkunaa tai välilehteä ei piirretä turhaan. Hyöty on suurin tableteilla ja lähiverkon kautta.
  *Lighter updates: the app sends the browser the full state first and then only the parts that changed (about a tenth of the data in the demo), and a hidden window or tab is not redrawn needlessly. The benefit is largest on tablets and over the local network.*
- **Kellon tarkistus** (Asennuksen tarkistus) kysyy ajan NTP-aikapalvelimelta; jos NTP on estetty, käytetään kolmen palvelimen mediaania. Aiemmin oikeassa ajassa oleva kello saattoi näkyä sekunteja väärässä olevana.
  *The clock check (Installation check) asks an NTP time server; if NTP is blocked, the median of three servers is used. Previously a correct clock could show as seconds off.*
- **Digipiitterit ja seuratut asemat:** jäljittävän digin välittämät paketit (esim. OH2RDK-7*,WIDE2*) kirjataan digille eikä yleisnimelle WIDE2; vanhat paketit korjataan kerran.
  *Digipeaters and watched stations: packets relayed by a tracing digi (e.g. OH2RDK-7*,WIDE2*) are credited to the digi, not to the alias WIDE2; old packets are corrected once.*
- **APRS-kartta:** rikkinäisen iGaten APRS-IS:ään välittämistä paketeista syntyneet "asemat", joiden kutsuna on polun osa (esim. WIDE2-1), eivät enää tule kartalle.
  *APRS map: "stations" whose callsign is a path element (e.g. WIDE2-1), created from packets a faulty iGate forwarded to APRS-IS, no longer appear.*

### Uutta 0.44.0:ssa / New in 0.44.0

- **Asennuksen tarkistus** (Ohjelma → Asennuksen tarkistus): käy läpi käytössä olevat toiminnot – oma kutsu, kotisijainti, yhteydet, koneen kello, salasanavarasto, levytila, radiot ja äänitaso, Direwolf, Pat, rigctld, lokipalvelut, GPS, openSPOT ja muut – ja kertoo, mikä puuttuu ja miten sen korjaa, linkki oikeaan asetukseen. Korjattavien määrä näkyy Ohjelma-välilehden merkissä.
  *Installation check (App → Installation check): goes through the features in use – your callsign, home location, connections, the computer's clock, password store, disk space, radios and audio level, Direwolf, Pat, rigctld, log services, GPS, openSPOT and more – and tells you what is missing and how to fix it, with a link to the right setting. The number of problems shows as a badge on the App tab.*
- **Yaesu FTM (vain vastaanotto):** FTM-100/300/310/400/500 PC-kaapelilla (esim. SCU-20) DATA-liittimeen, radiossa COM PORT: SPEED 9600 ja OUTPUT: PACKET. Ohjelma lukee radion kuulemat APRS-paketit kartalle eikä lähetä radiolle mitään. *Etsi radioni* tunnistaa tulosteen.
  *Yaesu FTM (receive only): FTM-100/300/310/400/500 with a PC cable (e.g. SCU-20) to the DATA jack, radio set to COM PORT: SPEED 9600 and OUTPUT: PACKET. The app reads the APRS packets the radio hears onto the map and sends nothing to the radio. Find my radio recognises the output.*
- **Winlink:** APRS-radiokomento `WL` (lukemattomat viestit) ja `WL HAE` (postin haku Patin oletusyhteydellä), vain omalla kutsulla; onnistuneet packet-, ARDOP-, VARA- ja PACTOR-yhteydet gatewayhin kirjataan lokiin Patin tapahtumalokista; ohje oman packet-gatewayn perustamiseen (luvat, Winlinkin hyväksyntä, laitteet ja ohjelmat).
  *Winlink: APRS radio command `WL` (unread messages) and `WL FETCH` (mail fetch with Pat's default connection), own callsign only; successful packet, ARDOP, VARA and PACTOR connections to gateways are logged from Pat's event log; a guide to setting up your own packet gateway (licences, Winlink approval, hardware and software).*
- **Valvonta:** Laivat- ja Lentokoneet-listoissa valinta *Vain tekstiviestejä lähettäneet* (AIS-turvallisuusviestit ja ACARS/VDL2-tekstit), viimeisin viesti rivillä.
  *Monitoring: the Ships and Aircraft lists have the option Only those that sent text messages (AIS safety messages and ACARS/VDL2 texts), with the latest message on the row.*
- Käyttöliittymän koodi on jaettu osiin jatkokehitystä varten; toiminta on ennallaan.
  *The user interface code is split into parts for further development; behaviour is unchanged.*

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
