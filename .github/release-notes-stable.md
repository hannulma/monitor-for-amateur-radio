**Vakaa versio 0.46.0.** Raspberry Pi -paketti, laitteen yhdistäminen koodilla sekä yhteensopivuustaulukko ja laiteohjeet. Alla myös 0.43–0.45-sarjojen uudistukset.
*Stable release 0.46.0 – a Raspberry Pi package, connecting a device with a code, and a compatibility table with hardware guides. The 0.43–0.45 series features are listed below.*

### Uutta 0.46.0:ssa / New in 0.46.0

- **Linux arm64 (Raspberry Pi 4/5, 64-bittinen Raspberry Pi OS):** oma paketti `…-linux-arm64.tar.gz`, Direwolf mukana; automaattinen päivitys tunnistaa sen. Kokeellinen – kerro, miten se toimii.
  *Linux arm64 (Raspberry Pi 4/5, 64-bit Raspberry Pi OS): a package of its own, `…-linux-arm64.tar.gz`, with Direwolf; automatic update recognises it. Experimental – please tell us how it works.*
- **Laitteen yhdistäminen ilman salasanaa:** lähiverkkokäytön kirjautumissivun *Pyydä hyväksyntä ohjelman koneelta* näyttää nelinumeroisen koodin, ja ohjelman omalle koneelle tulee kysymys samalla koodilla (Salli / Hylkää). Pyyntö vanhenee kahdessa minuutissa.
  *Connecting a device without the password: Ask for approval on the app's computer on the local network sign-in page shows a four-digit code, and the app's own computer gets a prompt with the same code (Allow / Deny). A request expires in two minutes.*
- **Yhteensopivuustaulukko** ([COMPATIBILITY](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/docs/COMPATIBILITY.md)): radiot, TNC:t ja muut laitteet tilalla testattu / kokeellinen / käyttäjän ilmoittama, sekä ohjeet *FTM-310 + SCU-20 Linuxilla* ja *Direwolf + Digirig*.
  *Compatibility table: radios, TNCs and other devices marked tested / experimental / user-reported, plus guides FTM-310 + SCU-20 on Linux and Direwolf + Digirig.*
- Julkaisun Linux-paketit testataan käännöksen jälkeen käynnistämällä ne. Asennusohjelman ja Python-paketin tekijä on nyt OH2BEA.
  *Release Linux packages are smoke-tested by starting them after the build. The installer's and Python package's publisher is now OH2BEA.*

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

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
