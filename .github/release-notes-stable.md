**Vakaa versio 0.47.0.** Ohjattu käyttöönotto käyttötavan mukaan, säävaroitukset Yhdysvalloista ja Kanadasta, tieliikennetiedotteet Ruotsista ja salamahälytys koko Pohjolassa. Alla myös 0.44–0.46-sarjojen uudistukset.
*Stable release 0.47.0 – a setup wizard by how you use the app, weather warnings from the United States and Canada, road traffic notices from Sweden and lightning alerts across the Nordic countries. The 0.44–0.46 series features are listed below.*

### Uutta 0.47.0:ssa / New in 0.47.0

- **Ohjattu käyttöönotto** kysyy, mihin käytät ohjelmaa (DMR ja BrandMeister, APRS netin kautta tai omalla radiolla, autossa tai tabletilla, yhteydet ja kelit, seuranta ja hälytykset, Winlink). Välilehdet valitaan sen mukaan, puheryhmät kysytään vain DMR-käyttäjältä, ja lopuksi ohjelma listaa juuri sinun tarvitsemasi asetukset – painike vie suoraan oikeaan kohtaan. Käytävissä myös ⋯-valikosta.
  *Setup wizard asks what you use the app for (DMR and BrandMeister, APRS over the internet or with your own radio, in the car or on a tablet, contacts and propagation, monitoring and alerts, Winlink). Tabs are chosen to match, talkgroups are asked only from DMR users, and at the end the app lists the settings you need – each button takes you straight there. Also available from the ⋯ menu.*
- **Säävaroitukset Pohjois-Amerikasta:** Yhdysvaltain sääpalvelu NWS / NOAA ja Environment Canada oman sijainnin mukaan (Palvelut → Säävaroitukset → Lähde).
  *Weather warnings from North America: the US National Weather Service (NWS / NOAA) and Environment Canada by your location (Services → Weather warnings → Source).*
- **Tieliikennetiedotteet Ruotsista** (Trafikverket): Palvelut → Tieliikennetiedotteet → Maa. Säde, tienumerot ja tiedotetyypit kuten Suomessa; listassa, APRS-kartalla, autonäkymässä ja hälytyksinä.
  *Road traffic notices from Sweden (Trafikverket): Services → Road traffic notices → Country. Radius, road numbers and notice types as in Finland; in the list, on the APRS map, in the car view and as alerts.*
- **Salamahälytys koko Pohjolassa ja Baltiassa:** Ilmatieteen laitoksen data kattaa myös Ruotsin, Norjan, Tanskan ja Baltian; merkintä korjattu.
  *Lightning alerts across the Nordic and Baltic countries: the FMI data also covers Sweden, Norway, Denmark and the Baltic states; label corrected.*
- **Asennuksen tarkistus** huomauttaa, jos varoitus-, salama- tai tieliikennelähde ei sovi kotisijaintiin.
  *The installation check points out when the warning, lightning or road traffic source does not fit your home location.*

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

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
