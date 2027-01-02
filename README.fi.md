# Monitor for Amateur Radio

**Työpöytäsovellus radioamatöörin asemalle** – samassa ohjelmassa [BrandMeister](https://brandmeister.network)-DMR-verkon
seuranta, **APRS** omien radioiden ja TNC:iden kautta (viestit, kartta asemasi kuulemista asemista, RF-kuuluvuus ja digit),
**yhteysloki** QRZ Logbook-, eQSL- ja HamQTH-lähetyksellä, **check-in-netit** yhteiseen Google-taulukkoon, **satelliittien ylilennot** sekä
avoimen datan **hälytykset** (säävaroitukset, avaruussää, revontulet, salamat, säteily, tieliikenne) tekstiviesteinä radioosi
(DMR-radio tai FM-radio, jossa on APRS-viestit).
Windows, macOS ja Linux; kaikki toimii omalla koneellasi.

Ohjelma sai alkunsa BrandMeister-puheryhmien seurannasta (*Monitor for BrandMeister*); julkaisutiedostot ja ohjelman
sisäiset nimet käyttävät edelleen sitä, jotta päivitykset ja tallennetut asetukset toimivat.

🌐 **Verkkosivusto: [hannulma.github.io/monitor-for-amateur-radio](https://hannulma.github.io/monitor-for-amateur-radio/)** – esittely, kuvat ja lataukset.

🇬🇧 [English README](README.md)

> [!NOTE]
> **Vakaa versio 0.58.0.** Uusimmat ominaisuudet tulevat ensin testiversioihin (beta), jotka voi ottaa käyttöön
> kohdasta *Ohjelma → Versio ja päivitykset*. Virheilmoitukset ja palaute:
> [Issues](https://github.com/hannulma/monitor-for-amateur-radio/issues).

![Seuranta](docs/screenshot-monitor-fi.png)

## Lataus ja asennus

Lataa uusin versio **[Releases](https://github.com/hannulma/monitor-for-amateur-radio/releases)**-sivulta
([Code signing policy](CODE_SIGNING.md) · [tietosuoja](PRIVACY.md)):

| Käyttöjärjestelmä | Tiedosto |
|---|---|
| Windows 10/11 | `MonitorForBrandMeister-<versio>-windows-setup.exe` (asennusohjelma) tai `…-windows-portable.zip` (ilman asennusta) |
| macOS 11+ (Intel ja Apple Silicon M1–M4) | `MonitorForBrandMeister-<versio>-macos-universal.dmg` |
| Linux x86_64 | `MonitorForBrandMeister-<versio>-linux-x86_64.tar.gz` |
| Linux arm64 (Raspberry Pi 4/5, 64-bittinen) | `MonitorForBrandMeister-<versio>-linux-arm64.tar.gz` (kokeellinen) |
| Python 3.9+ (mikä tahansa käyttöjärjestelmä) | `monitor_for_brandmeister-<versio>-py3-none-any.whl` |

Ohjelma käynnistää koneellesi pienen paikallisen palvelimen (`http://127.0.0.1:8765/`, mitään ei avata verkkoon).
Windowsissa ja macOS:ssä käyttöliittymä avautuu **omaan ikkunaansa**. Ikkunan sulkeminen jättää ohjelman taustalle:
seuranta ja hälytykset jatkuvat, ja ikkunan saa takaisin kuvakkeesta (Windows: ilmaisinalue, macOS: valikkorivi).
Kokonaan ohjelma suljetaan kuvakkeen valikosta, kohdasta **Ohjelma → Sulje ohjelma** tai macOS:ssä Cmd+Q:lla.
Selaimessa käyttämisen voi valita kohdassa **Ohjelma → Ulkoasu → Käyttöliittymä**; Linuxissa ohjelma avautuu
aina selaimeen. Jos ohjelma on jo käynnissä, uusi käynnistys vain avaa ikkunan tai sivun.

### Ensimmäinen käynnistys

Ohjelmia ei ole allekirjoitettu (allekirjoitusvarmenteet maksavat), joten käyttöjärjestelmä varoittaa:

- **Windows:** SmartScreen näyttää *"Windows suojasi tietokonettasi"* → **Lisätietoja → Suorita silti**.
  Asennusohjelma ei vaadi järjestelmänvalvojan oikeuksia, ja siinä voi valita käynnistyksen Windowsin mukana.
- **macOS:** avaa `.dmg` ja vedä ohjelma *Ohjelmat*-kansioon. Ensimmäisellä käynnistyksellä macOS estää
  avaamisen → **Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti** (tai oikea klikkaus → *Avaa*).
- **Linux:** `tar xzf MonitorForBrandMeister-*.tar.gz && ./monitor-for-brandmeister/monitor-for-brandmeister`.
  Ensimmäisellä käynnistyksellä ohjelma lisää sovellusvalikkoon käynnistimen *Monitor for Amateur Radio* kuvakkeineen
  (`~/.local/share/applications`), jonka voi kiinnittää telakkaan. Jos olet tehnyt ohjelmalle oman käynnistimen,
  siihen päivitetään kuvake ja nimi. Pidä ohjelmatiedosto samassa paikassa (käynnistin osoittaa siihen).

Ensimmäisellä käynnistyksellä **ohjattu käyttöönotto** kysyy kielen ja yksiköt, mihin käytät ohjelmaa (DMR ja
BrandMeister, APRS netin kautta tai omalla radiolla, autossa tai tabletilla, yhteydet ja kelit, seuranta ja hälytykset,
Winlink), kutsutunnuksen ja kotisijainnin sekä – DMR-käyttäjältä – seurattavat puheryhmät. Näytettävät välilehdet
valitaan käyttötapojen mukaan, ja lopuksi ohjelma listaa juuri sinun käyttöösi tarvittavat asetukset painikkeineen.
Palvelujen lähteet (säävaroitukset, tieliikenne, revontulet, säteily) ohjelma ehdottaa kotisijaintisi maan mukaan; voit
vaihtaa ne milloin tahansa *Palvelut*-välilehdellä, eikä käyttöönotto muuta lähdettä, jonka olet itse valinnut.
Jokaisen vaiheen voi ohittaa, ja ohjatun käyttöönoton voi käydä uudelleen ⋯-valikosta.

### Asennus pipillä

```
pip install monitor_for_brandmeister-<versio>-py3-none-any.whl
monitor-for-brandmeister        (tai: python -m bmmonitor)
```

Valitsimet: `--port 9000`, `--no-browser` (omassa ikkunassa: käynnisty taustalle), `--browser` (selain oman
ikkunan sijaan), `--demo` (keksitty testiliikenne), `--diag` (näyttää mitä
BrandMeister lähettää), `-v` (enemmän lokia).

## Välilehdet

Kaikki kartat (APRS-kartta, Radiosää, satelliitit, toistinkartta) saa koko ruudulle kartan ⛶-painikkeesta; Esc tai sama
painike palauttaa. Karttojen ja lokin valikkojen valinnat (esim. jakso, paketit, aikaikkuna, lähetysmuoto) muistetaan
tässä selaimessa.

Välilehdet on ryhmitelty ohuilla pystyviivoilla: **BrandMeister · Tilastot · Check-in │ APRS · Syötteet · Winlink │ HF · Lokit │ Palvelut · Satelliitit · Valvonta · Radiosää · Aktivoinnit · Työkalut │ Ohjelma**.

### BrandMeister
- **Puheryhmät:** lähetys juuri nyt (vihreä LÄHETYS), viimeisin yhteys, puhuja, kesto, toistin/hotspot,
  avausten määrä ja yhteenlaskettu puheaika. Välilehden nimen perässä näkyy antennikuvake, kun jossakin seuratussa
  ryhmässä on lähetys käynnissä. Kaiutinpainike aloittaa ryhmän **kuuntelun** (useita ryhmiä
  voi kuunnella yhtä aikaa; ryhmiä 1–90 ei voi kuunnella).
- **Viimeisimmät puhelut:** 10, 25, 50 tai 100 viimeisintä, suodatettavissa puheryhmän mukaan. Käynnissä olevat lähetykset näkyvät
  listan ylimpinä LÄHETYS-merkillä ja kasvavalla kestolla; päättyessään ne siirtyvät tavallisiksi riveiksi.
- **Kirjaa yhteys (QSO) lokiin:** kun puhut, toinen asema vastaa ja puhut vielä uudelleen samassa puheryhmässä (oma–toinen–oma, vuorojen väli enintään 3 min; pelkkä check-in-netin kuittaus ei riitä) tai
  pidätte yksityispuhelun, yhteys näkyy ehdokkaana. *Lisää lokiin* avaa valmiiksi täytetyn lomakkeen (tila DMR); *Ohita* poistaa ehdokkaan.
  Ehdokkaat odottavat (myös ohjelman uudelleenkäynnistyksen yli), kunnes lisäät tai ohitat ne, kuitenkin enintään 7 päivää.
  Loki tallentuu oletuksena paikallisesti; lähetys QRZ.comiin, eQSL:ään ja HamQTH:hon on valinnainen.
- **Toistinkartta** (saman osion otsikon valinnalla *QSO-loki / Toistinkartta*): seurattujen puheryhmien liikenne
  kartalla viimeisen 30 minuutin ajalta. Puhuja näkyy toistimen tai hotspotin kohdalla, jonka kautta hän lähetti
  (oma sijainti ei ole tiedossa); käynnissä oleva lähetys sykkii kutsun kanssa, vanhemmat himmenevät. Hotspottien
  sijainti karkeistetaan noin 5–10 km:n tarkkuuteen. Kartan alue valitaan automaattisesti seurattujen puheryhmien
  maatunnuksista (esim. 244 → Suomi, 262 → Saksa, 91 → maailma); valikosta voi valita myös maailman, Euroopan, yksittäisen
  maan tai tallentaa oman näkymän. Maailmankartalla maat väritetään puhujien DMR-ID:n maan mukaan. Laitteiden sijainnit
  haetaan BrandMeisterista vain, kun kartta on näkyvissä, ja ne pidetään muistissa kuukauden. Yhteysehdokkaiden
  tunnistus jatkuu kartan aikana, ja uusi ehdokas näkyy otsikossa.
- **Netit tänään ja huomenna:** FinDMR-kierros ([6kw.fi](https://6kw.fi/findmr/)), W0WC:n BrandMeister-nettikalenteri
  ja omat ICS-kalenterit sekä oma lista. Ajat omassa ajassa, "käynnissä – liikennettä" kun netin puheryhmässä
  puhutaan, kuuntelu- ja check-in-painikkeet, muistutus ennen seurattujen puheryhmien nettejä.

### Lokit
- **Loki:** omat yhteydet (aika UTC, kutsu, nimi, kaista, tila, raportit, kommentti), haku, suodatus tilan mukaan,
  muokkaus ja poisto, yhteyden lisäys käsin sekä vienti **ADIF**- (.adi) ja CSV-tiedostoksi.
- **Tila (mode):** pikapainikkeet SSB · CW · AM · FM · RTTY · PSK31 · D-STAR · DMR · C4FM sekä valikko kaikista ADIF-tiloista
  (esim. FT8, FT4, JS8, SSTV, M17). Digitaaliset puhetilat viedään ADIF-muodossa DIGITALVOICE / DMR, DSTAR tai C4FM ja PSK31 muodossa PSK / PSK31.
  Raportin oletus vaihtuu tilan mukaan: puhe 59, CW ja datatilat 599. BrandMeisterista tunnistetut yhteydet ovat aina DMR.
- **Etenemistapa (PROP_MODE):** BrandMeisterista tunnistetut yhteydet merkitään internet-avusteisiksi (ADIF `PROP_MODE=INTERNET`),
  samoin käsin lisätyt DMR-, D-STAR-, C4FM- ja M17-yhteydet oletuksena; valittavissa myös toistin, satelliitti ja EchoLink.
  Lokin voi suodattaa etenemistavan mukaan, ja jokaisessa palvelussa voi valita *Älä lähetä internetin kautta pidettyjä
  yhteyksiä* (ne eivät kelpaa useimpiin diplomeihin; ohitetun voi lähettää käsin ↻-painikkeella).
- **Asetukset** (välilehden alimpana): oma kutsu ja lokaattori, oletusraportti, -kaista ja -tila (käsin lisättävät), tunnistus päälle/pois sekä QRZ Logbook, eQSL ja HamQTH.
- **QRZ Logbook:** lokiin lisätyt yhteydet lähetetään QRZ.comin lokikirjaan (vaatii QRZ-tilauksen, XML-taso tai ylempi).
  API-avain tallennetaan salasanavarastoon. Jokaisen yhteyden lähetystila näkyy lokissa; epäonnistuneet voi lähettää uudelleen.
- **eQSL:** lokiin lisätyt yhteydet lähetetään eQSL.cc:hen (ilmainen tili): käyttäjätunnus, salasana ja valinnainen QTH-lempinimi.
  **eQSL:n rajapinta ei hyväksy yli 14 merkin salasanaa** – vaihda tarvittaessa lyhyempi salasana eQSL.cc:ssä (ohjelma varoittaa).
  Muokkaukset eivät päivity eQSL:ään jälkikäteen.
- **HamQTH:** lokiin lisätyt yhteydet lähetetään HamQTH.comin lokikirjaan heti; myös muokkaukset ja poistot päivittyvät. Tarvitset
  oman API-avaimen (HamQTH → Settings → Apps and API keys, alkaa `hqk_`); salasanaa ei tarvita. *Lokin lähetys: [HamQTH.com](https://www.hamqth.com/)*
  – HamQTH toivoo, että rekisteröidyt ja pidät profiilisi ajan tasalla.
- **Wavelog / Cloudlog:** oma tai palveluntarjoajan palvelin; osoite, API-avain ja asemaprofiili (Testaa-painike hakee profiilit).
  Rajapinta ei tue muokkausta eikä poistoa.
- **Club Log:** sähköposti ja Club Login *sovellussalasana*; yhteydet lähtevät yksi kerrallaan heti, useampi jonossa oleva
  yhtenä eränä. Jos Club Log hylkää tunnukset, lähetys pysähtyy heti (Club Login vaatimus). Internetin kautta pidettyjä
  yhteyksiä ei oletuksena lähetetä.
- **HRDLog.net:** kutsu ja upload code (profiilisivulta); myös muokkaukset ja poistot päivittyvät.
- **Autonäkymä** (`/car`, linkki *Autonäkymä* yläpalkissa; Asetukset → Autonäkymä): iso näkymä autoon tai kentälle
  iPadilla tai puhelimella – kartta, jossa oma sijainti ja APRS-asemat, nyt (tai viimeksi) äänessä oleva asema
  puheryhmineen, edelliset puhujat ja viestit (sinulle tulleet APRS-viestit ja DMR-tekstiviestit). Kaksi asettelua
  (kartta ja paneeli / kartta koko näytöllä), päivä/yö, *Lue ääneen* (laitteen puhe lukee uudet viestit ja halutessa
  kertoo uuden puhujan) ja *Pikavastaus* (enintään 6 omaa vastausta APRS-viestinä). Oma sijainti tulee laitteelta, kun
  yhteys on salattu (lähiverkon HTTPS), muuten ohjelman GPS:ltä tai kotisijainnista; näyttö pysyy päällä. Lisää näkymä
  Koti-valikkoon: sillä on oma kuvake, joka avautuu suoraan autonäkymään. Kartalle voi valita (Asetukset →
  Autonäkymä) tieliikennetiedotteet, lentokoneet ja laivat auton ympäriltä: autonäkymä kertoo silloin laitteen
  sijainnin ohjelmalle, joka hakee ne sijainnin ympäriltä (kotisijainnin sijaan, 3 min ajan viimeisestä sijainnista).
  Tieliikennehälytys viestilistassa (myös radioon tullut viesti) on linkki: napautus näyttää tapahtumapaikan kartalla.
  Viestin voi piilottaa ✕-painikkeella (muistetaan laitteessa; Palauta piilotetut tuo takaisin).
  Valinnaisesti myös kaikille osoitetut APRS-viestit (CQ, QST, ALL): Asetukset → Autonäkymä.
  Suomessa ja Ruotsissa valinnaisesti myös kelikamerat kartalle; niissä ja Liettuassa **ajokeli** lähimmältä tiesääasemalta (ilman ja tienpinnan
  lämpötila, keli, tuuli, näkyvyys; liukkaudesta punainen varoitus ja puheena, jos *Lue ääneen* on päällä), Suomessa myös junat.
  Fintraffic Digitraffic, Trafikverket ja Via Lietuva.
  Tekstien ja osioiden koko (Erittäin pieni, Pieni, Normaali, Suuri) valitaan samassa paikassa; pienempi koko jättää kartalle enemmän tilaa.
  Sivupalsta vierii, kun osiot eivät mahdu näytölle; *Lue ääneen* ja *Pikavastaus* pysyvät näkyvissä.
  Valinnaisesti APRS-IS-asemat auton ympäriltä (30 km): APRS-IS-suodatin seuraa auton sijaintia.
- **Matkavahti** (Palvelut → Matkavahti): kun asemasi liikkuu, ohjelma kertoo, mitä edessä on – tieliikennetiedotteet
  (Suomi, Ruotsi, Liettua; maa vaihtuu sijainnin mukaan), liukkaan tien ja säävaroitukset. Tiedot näkyvät autonäkymässä, tulevat
  puheena (*Lue ääneen*) ja halutessasi tekstiviestinä radioon. Sijainti tulee autonäkymän laitteelta, ohjelman GPS:ltä tai oman
  radion APRS-paketeista. Määränpää on vapaaehtoinen: kirjoita se asetuksiin tai paina autonäkymän karttaa pitkään. Reittiä ei
  lasketa: ohjelma katsoo kulkusuuntaan (onnettomuudet ja suljetut tiet valitulta matkalta, tietyöt enintään 15 km:n päästä).
  Jokaisesta asiasta kerrotaan kerran, ja radioviestien välillä on vähimmäisväli.
- **Tieliikennetiedotteet APRS-kartalla** (taso *Tieliikenne*): Palvelut-välilehden tieliikennetiedotteiden rajausten
  (säde, maakunnat, tiet, tiedotetyypit) mukaiset aktiiviset tiedotteet merkkeinä ja tieosuuksina; merkistä lyhyt
  kuvaus, paikka, voimassaoloaika ja lisätiedot. Suomi (Fintraffic Digitraffic), Ruotsi (Trafikverket) ja Liettua (Via Lietuva).
- **QSL-kortit** (Lokit → QSL-kortit): tulostettavat tarrat (PDF, A4-arkit 3×8, 3×7, 2×7, 2×4 – esim. Avery L7160/L7159/
  L7163/L7165) paperisiin QSL-kortteihin. Saman aseman yhteydet tulevat samalle tarralle (päivä, UTC, MHz, moodi,
  lähetetty RST, QSL via); valitse lähettämättömät, aikaväli tai kutsu, ohita arkin jo käytetyt tarrat ja merkitse kortit
  lähetetyiksi. Yhteyden tiedoissa on *QSL-kortti lähetetty / saatu* ja *QSL via* (ADIF QSL_SENT/QSL_SDATE,
  QSL_RCVD/QSL_RDATE, QSL_VIA), ja saadut kortit voi laskea vahvistuksiksi Diplomeissa.
- **Diplomit** (Lokit → Diplomit): pidetyt ja vahvistetut DXCC-maat kaistoittain ja tiloittain, lokaattoriruudut
  kartalla ja VUCC-eteneminen (6 m, 2 m, 70 cm… ja satelliitti) sekä kaista × CW/puhe/data -ruudukko. Valitse, mitkä
  vahvistukset lasketaan (LoTW, eQSL, QRZ) ja lasketaanko vain suorat radioyhteydet (oletus: internetin, toistimen tai
  EchoLinkin kautta pidetyt eivät kelpaa DXCC:hen eivätkä VUCC:hen). Maa päätellään kutsun etuliitteestä (ARRL:n
  DXCC-lista, [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json)); LoTW:n tai tuodun ADIF-tiedoston DXCC-tieto
  menee edelle. Kirjauslomake näyttää maan jo kutsua kirjoitettaessa ja merkitsee uuden maan tai kaistan. Kaikki
  lasketaan paikallisesti, myös ilman verkkoa.
- **Kilpailut** (Lokit → Kilpailu): kilpailutilassa uudet yhteydet saavat kilpailun tunnuksen ja lähetetyn sanoman
  (juokseva sarjanumero tai kiinteä sanoma, esim. kunta), kirjauslomake varoittaa tuplasta jo kutsua kirjoitettaessa
  (sääntö: sama kaista ja tila, sama kaista tai kerran kilpailussa), ja *Lataa Cabrillo* tekee Cabrillo 3.0 -tiedoston
  luokkaotsakkeineen esim. SRAL:n kilpailuihin ja Field Dayhin. Sanoma on myös ADIF-viennissä (STX/SRX).
- **WSJT-X / JTDX / MSHV / JS8Call / FreeDV:** ohjelma kuuntelee WSJT-X:n UDP-viestejä (oletus 127.0.0.1:2237 tai GridTrackerin/JTAlertin
  kanssa jaettu monilähetysosoite). Kun kirjaat yhteyden WSJT-X:ssä, se tulee suoraan tähän lokiin ja valittuihin
  lokipalveluihin (vain kerran); vastaanottamasi asemat näkyvät Radiosään kartalla (lokaattorista tai etuliitteen
  maasta), myös ilman verkkoyhteyttä. Tilassa ohjelma, taajuus, bandi, tila ja vastaanottojen määrä. Useampi ohjelma
  voi olla käytössä yhtä aikaa. JS8Call: versio 2.5 tai uudempi, WSJT-X-yhteensopiva UDP-palvelin päälle. FreeDV: versio 2.2 tai uudempi,
  *Enable QSO Logging*. Valinnainen **korostus** värittää WSJT-X:n ikkunassa asemat, joiden maata, bandia tai lajia lokistasi vielä puuttuu
  (WSJT-X:ssä *Accept UDP requests*). Valinnainen **vastaaminen** (oletuksena pois): HF-listan *Vastaa*-painike pyytää WSJT-X:ää vastaamaan
  asemalle, jonka CQ on juuri kuultu. Ohjelma kysyy aina vahvistuksen, koska lähetys voi alkaa heti, ja *Pysäytä lähetys* katkaisee sen.
  Ilman painallustasi ohjelma ei vastaa kenellekään.
- **Vahvistukset (QSL):** ohjelma hakee vahvistukset **QRZ Logbookista** (sama API-avain), **eQSL:n** saapuneista
  korteista (sama tunnus) ja **LoTW:stä** (Logbook of the World: käyttäjätunnus ja salasana; TQSL:ää ei tarvita) ja
  merkitsee ne lokin QSL-sarakkeeseen. Vahvistus liitetään yhteyteen, kun kutsu ja kaista ovat samat ja aikaero on
  enintään 30 min. Haku automaattisesti 12 tunnin välein tai käsin (*Hae vahvistukset nyt*). Lokin voi suodattaa
  vahvistettuihin, vahvistamattomiin tai palvelun mukaan, ja ADIF-vienti sisältää vahvistukset. HamQTH:n rajapinnasta
  vahvistuksia ei voi hakea.
- **ADIF-tuonti:** *Tuo ADIF…* tuo yhteydet toisesta lokiohjelmasta (esim. Log4OM, N1MM+, WSJT-X). Ennen tuontia näet,
  montako uutta, jo lokissa olevaa (sama kutsu ja kaista, ±15 min) ja virheellistä yhteyttä tiedostossa on. Tuotuja
  yhteyksiä ei lähetetä palveluihin automaattisesti. **QRZ-lokista** voi tuoda yhteydet, jotka puuttuvat omasta lokista.
- **PSK Reporter** (valinnainen, oletuksena pois): kirjatut suorat radioyhteydet ilmoitetaan
  [PSK Reporteriin](https://pskreporter.info/) yhteyslokin merkinnällä (toisen aseman kutsu, taajuus, moodi, lokaattori
  ja aika sekä oma kutsu ja 4- tai 6-merkkinen lokaattori). Internetin, toistimen tai EchoLinkin kautta pidettyjä
  yhteyksiä, yhteyksiä ilman taajuutta, yli vuorokauden vanhoja ja ADIF-tuonnissa tulleita ei ilmoiteta. Sama kutsu
  enintään kerran tunnissa, paketit noin viiden minuutin välein. Koelähetys menee PSK Reporterin testivastaanottimeen
  (ei julkaista). Lokissa näkyy tila (odottaa / ✓ / ohitettu) ja merkki 👂, kun yhteyden toinen asema raportoi
  kuulleensa sinut samalla bandilla (PSK Reporter tai RBN; vaatii Radiosään päälle).

![Loki](docs/screenshot-logs-fi.png)

### APRS
- **APRS-viestit:** kutsusi kaikkien SSID:iden saapuvat ja lähtevät APRS-viestit, myös BrandMeisterin kautta
  DMR-radiosta lähtevät. Viestiä klikkaamalla voit vastata suoraan (valittavissa millä SSID:llä). Uusien viestien
  määrä näkyy APRS-välilehden nimen perässä; työpöytäilmoituksen voi ottaa käyttöön APRS-asetuksista.
  Halutessasi viestit, kuittaukset ja komentojen vastaukset lähtevät myös radiolla
  (APRS → Asetukset → Viestit → APRS-viestit radiolla; reitti automaattinen / APRS-IS / radio / radio ja APRS-IS, oletuksena pois).
  Valinta *Näytä kaikki kuultu liikenne* näyttää lisäksi radiolta kuullut muille osoitetut viestit, tiedotteet (BLN)
  ja niiden kuittaukset himmennettyinä; niitä ei kuitata eikä niistä hälytetä.
- **SDR-tikku ilman radiota:** edullinen RTL-SDR-tikku (piiri RTL2832U tai RTL2838U, merkillä ei ole väliä), Airspy R2 tai Airspy Mini kuuntelee APRS:ää (2 m, 70 cm tai
  satelliittitaajuus), lentokoneita (ADS-B, 1090 MHz), lentokoneiden tekstiviestejä (VDL2 noin 137 MHz ja perinteinen ACARS noin 131 MHz), laivoja (AIS, 162 MHz), lyhytaaltoja tai 2 m:n ja 70 cm:n FM-puhetta (katso [HF](#hf)). Kytke tikku, avaa *Ohjelma → SDR-tikku* ja valitse, mitä se kuuntelee;
  ohjelma käynnistää mukana tulevat purkuohjelmat taustalle. APRS-tikku toimii kuin vain vastaanottava radio: kartta, iGate,
  kuuluvuus ja *Kuulunko minä?*. Lentokoneet näkyvät kartan lentokonetasolla ja viestit Valvonta-välilehdellä ja
  koneen tiedoissa; yksi tikku osaa myös vuorotella näitä kahta tai VDL2:ta ja ACARSia. Kahdella tikulla molempia voi kuunnella koko ajan. VDL2- ja ACARS-kanavat ohjelma valitsee kotisijainnin mukaan. Ne voi
  valita myös itse, tai lisätä oman taajuuden tikun lisäasetuksissa (enintään 8 yhtä aikaa); lähetystavan ohjelma päättelee taajuudesta ja kertoo, jos kanavat eivät mahdu samaan kaistaan. Tikun tilassa näkyy, millä kanavilla on liikennettä. Laivat näkyvät kartan laivatasolla ja Valvonta-välilehdellä. Tikulla on yksi käyttö kerrallaan, ja useampi tikku
  voi toimia rinnakkain. Tikun tilan näkee ja käytön voi vaihtaa myös HF- ja Valvonta-välilehdillä. *Testaa tikku* tarkistaa tikun
  ja tekee kopioitavan raportin. Vanhemmat virittimet toimivat rajoillaan: FC0013 kuulee lentokoneita heikommin, ja FC0012 ei yllä
  lentokoneiden 1090 MHz:iin; ohjelma kertoo tästä. RTL-SDR-tikku tarvitsee Windowsissa kerran
  WinUSB-ajurin (ohjelma näyttää vaiheet Zadigilla), Airspy ei tarvitse erillistä ajuria. Linuxissa oikeuden antaa jakelun paketti
  rtl-sdr tai airspy. Tikulla ei voi lähettää.
- **Koko 2 metriä yhdellä tikulla:** valitse tikun käytöksi *Koko 2 metriä: APRS, satelliitit ja kuuntelu*. Tikku kuulee silloin koko 144–146 MHz:n alueen
  kerralla: APRS-asemat (144,800 MHz tai maan oma taajuus) ja satelliittien APRS (145,825 MHz) puretaan kartalle koko ajan, ja samalla voit kuunnella
  HF-välilehdellä mitä tahansa 2 metrin taajuutta ja katsoa vesiputousta. Satelliitit ovat APRS-osassa oma radionsa, joten ne voi rajata kartalla.
  Tikun kortti kertoo, jos tietokone ei ehdi käsitellä kaikkia näytteitä.
- **Äänikorttiradio ilman muita ohjelmia:** radiotyyppi *Äänikortti, packet 1200 (ohjelman oma Direwolf)* radiolle, jonka
  ääni on kytketty tietokoneen äänikorttiin (esim. Yaesu HRI-200, SignaLink, Digirig tai radion USB-ääni). Ohjelma
  käynnistää mukana tulevan [Dire Wolfin](https://github.com/wb2osz/direwolf) taustalle ja kirjoittaa sen asetukset itse:
  valitset äänikortin (tulo ja lähtö), nopeuden (1200 VHF/UHF, 300 HF – HF:llä seitsemän rinnakkaista demodulaattoria sietää virhevirityksen) ja lähettimen avauksen – radion ohjauksella
  (rigctld, esim. HRI-200), sarjaportin RTS- tai DTR-linjalla (esim. Digirig Mobile), äänikortin CM108-GPIO:lla (Digirig Lite, AllScan) tai VOX.
  Tilarivillä näkyy äänitaso (hyvä noin 30–70) ja virheet selkokielisinä (esim. äänikortti toisen ohjelman käytössä).
  Äänikorttia voi käyttää vain yksi ohjelma kerrallaan: sulje NeoAPRS tai Graywolf, jos ne käyttävät samaa korttia.
  macOS kysyy ensimmäisellä kerralla luvan mikrofoniin (äänikortin tulo). Radion tilassa näkyy kuultujen pakettien
  äänitaso (viimeisin ja keskiarvo). *Äänitasot…* säätää Linuxissa äänikortin tulo- ja lähtötasoa suoraan (ALSA-mikseri);
  Windowsissa ja macOS:ssä se avaa järjestelmän ääniasetukset. *Testaa lähetys* lähettää lyhyen tilaviestin ilman
  digipolkua lähettimen avauksen ja lähtötason tarkistamiseen.
- **KISS-palvelin muille ohjelmille** (APRS → Asetukset → Radio ja yhteydet): kun BM Monitor omistaa radion, muut
  ohjelmat (esim. NeoAPRS) voivat käyttää sitä KISS TCP:llä, oletusportti 8002. Kaikki kuullut paketit ja ohjelman omat
  lähetykset välitetään asiakkaille, ja niiden kehykset lähetetään radiolla (enintään yksi 2 s välein; valinnaisesti
  vain vastaanotto). Oletuksena vain tältä koneelta (127.0.0.1); lähiverkon voi sallia erikseen varoituksen kera.
- **GPS-vastaanotin** (APRS → Asetukset → Sijainti ja majakka): mikä tahansa NMEA 0183 -standardia lähettävä GPS, ei sidottu
  tiettyyn malliin: USB-tikku tai Bluetooth-GPS sarjaporttina (nopeus tunnistetaan automaattisesti), gpsd (Linux, Mac)
  tai NMEA verkon yli (TCP, esim. puhelimen GPS-jakosovellus). Näyttää sijainnin tilan, satelliitit, HDOP:n, lokaattorin,
  korkeuden, nopeuden ja suunnan. Majakka voi lähettää GPS-sijainnin, ja kotisijainti voi halutessa seurata GPS:ää, kun
  olet siirtynyt 1–25 km (säähälytykset, salamat ja etäisyydet kulkevat mukanasi).
- **SmartBeaconing**: GPS-sijainnilla majakka lähtee sitä tiheämmin, mitä nopeammin liikut (nopein väli 1–5 min
  valitusta nopeudesta alkaen), aina selvässä käännöksessä (vähintään 30 s välein) ja paikallaan tavallisella välillä;
  liikkeessä mukana suunta, nopeus ja korkeus.
- **Etäisyys ja suunta APRS-kartalla**: jokainen kartan ponnahdusikkuna näyttää etäisyyden ja suunnan GPS-sijainnistasi
  (tai kotoa); 📏-työkalu mittaa etäisyyden ja suunnan klikkaamiesi pisteiden välillä, ⌖ keskittää kartan sijaintiisi,
  ja GPS-sijaintisi näkyy kulkusuuntaan osoittavana nuolena.
- **Asemakortti ja seurattavat asemat** (APRS-kartan ponnahdusikkuna → *Asemakortti*): yhdessä ikkunassa aseman reitti
  kartalla, nopeus, korkeus, kommentti, mitä kautta oma radiosi on sen kuullut, viimeisimmät paketit ja viestinne. *Seuraa*
  ottaa aseman seurantaan: ilmoitus tulee, kun asema alkaa taas kuulua, lähtee liikkeelle, saapuu valitsemallesi alueelle
  tai poistuu sieltä tai hiljenee. Seurattavat näkyvät kartalla tähdellä ja omassa taulukossaan.
  Kortti kertoo myös, millä radiolla tai ohjelmalla asema lähettää, ja aseman kommentissaan ilmoittaman
  **kuuntelutaajuuden**, jolle CAT-ohjatun radion voi virittää yhdellä painikkeella (toistinväli ja CTCSS mukana).
- **Viesti, joka lähtee, kun asema kuuluu** (viestilomakkeen *Milloin* tai asemakortti): viesti odottaa 6 h – 7 vrk ja lähtee,
  kun vastaanottajan mikä tahansa paketti kuullaan. Jos asema ei kuittaa sitä, ohjelma yrittää uudelleen seuraavalla
  kuulemisella. Saat ilmoituksen, kun viesti on perillä tai vanhenee.
- **Oma kuuntelutaajuus majakassa** (APRS → Asetukset → Sijainti ja majakka): kiinteä taajuus tai CAT-ohjatun radion taajuus
  kommentin alussa muodossa `145.500MHz`, jonka monet APRS-radiot osaavat virittää yhdellä painalluksella.
- **APRS-kyselyt**: ohjelma vastaa muiden kyselyihin (`?APRSD` suoraan kuullut asemat, `?APRST` mitä reittiä kysely tuli,
  `?APRSH` kutsu, `?APRSM`, `?APRSO`, `?APRSP`, `?APRSS`, `?VER?`), ja voit kysyä samat asiat muilta asemakortista tai
  viestilomakkeen palveluista. Vastausten määrä on rajattu; vastaamisen voi kytkeä pois (APRS → Asetukset → Viestit).
- **Omat objektit** (APRS → Omat objektit, tai pitkä painallus tai hiiren oikea painike APRS-kartalla): merkitse muille paikka,
  esimerkiksi tapahtuma, kokoontuminen tai este. Valitset nimen, symbolin, kommentin, voimassaolon ja toistovälin sekä sen,
  lähteekö objekti radiolla, APRS-IS:ään vai molempiin. Kun poistat objektin tai sen aika päättyy, ohjelma lähettää poistoviestin.
- **LoRa-APRS** (433 MHz, kokeellinen): LoRa-laite, joka tarjoaa KISS-portin verkossa tai USB:llä (esim. ESP32-levy ja CA2RXU:n
  iGate-ohjelma), lisätään radioksi, jonka käyttö on *LoRa-APRS*. Sillä kuullut asemat merkitään kartalla tunnuksella LoRa.
  LoRa on oma kaistansa: lähetyspolku on lyhyt, eikä digi toista LoRa-paketteja, ellet valitse niin.
- **APRS-hätäviestien hälytys** (APRS → Asetukset → Hälytykset): ohjelma hälyttää, kun asema lähettää sijaintinsa hätätilassa
  (radion valikon Emergency tai kommentin `!EMERGENCY!`). Hälytys tulee oletuksena myös hiljaisina tunteina. Ohjelma ei
  ilmoita viranomaisille: jos hätä on todellinen, soita hätänumeroon.
- **APRS-tiedotteet ja ryhmät** (APRS → Tiedotteet ja ryhmät): tiedotteet (BLN0–9), ilmoitukset (BLNA–Z) ja
  ryhmätiedotteet (esim. BLN1WX) radiolta sekä APRS-IS:stä lähialueelta (lähettäjän kutsun maa, 300/1000/3000 km) tai
  valitsemistasi ryhmistä yhdellä taululla (toistot yhdistetään, uusi teksti korvaa vanhan). Oma tiedote radioon,
  APRS-IS:ään tai molempiin: toisto heti, 2 ja 10 min kuluttua ja sitten 20/30 min välein 1–24 h. **ANSRVR-ryhmäviestit**:
  liity ryhmään, lähetä kaikille jäsenille (yksi viesti 30 minuutissa ANSRVR:n sääntöjen mukaan), jäsenyys jatkuu
  automaattisesti, ja saapuvat ryhmäviestit merkitään APRS-viesteihin ryhmän nimellä.
- **Oma asema: majakka ja iGate** (APRS → Asetukset → Sijainti ja majakka sekä iGate ja toisto): ohjelma voi korvata NeoAPRS:n tai Graywolfin kokonaan.
  *Sijaintimajakka* lähettää kotisijainnin (tai GPS-sijainnin) valitulla kutsulla (tyhjä = APRS-IS-tunnus), symbolilla ja kommentilla
  10–240 min välein radiolla, APRS-IS:ään tai molempiin; polku ja sijainnin tarkkuus (tarkka / ~200 m / ~2 km / ~20 km)
  valittavissa, *Lähetä nyt*. *iGate* välittää radiolla kuullut paketit APRS-IS:ään ohjelman omalla APRS-IS-yhteydellä
  (qAR, tai qAO, jos verkosta radioon -suunta ei ole käytössä; tunnus ja passcode tarvitaan). Vain radioamatöörikutsujen paketit välitetään: kutsun pitää olla oikean
  muotoinen ja etuliitteen ITU:n jakama (esim. Q5VAN-7, taktiset nimet ja N0CALL hylätään; hylätyt näkyvät tilassa). Ei välitetä NOGATE- ja RFONLY-paketteja, internetistä tulleita, kolmannen
  osapuolen paketteja, omia eikä samaa pakettia uudelleen 30 s sisällä.
  Valinnainen *verkko → radio* (oletus pois) lähettää radiolla APRS-IS:n viestit ja kuittaukset asemille, jotka on kuultu
  radiolla (suoraan tai digin kautta) 10/30/60 min sisällä ja jotka eivät ole itse APRS-IS:ssä: kolmannen osapuolen muodossa
  (`}`), sama viesti vain kerran ja ei, jos se kuultiin jo radiolla; enintään 2–10 viestiä minuutissa ja 3 samalle asemalle.
  Muita sijainteja ei välitetä radioon; iGate-ohjeen mukaan vain viestin lähettäjän tuore sijainti (alle 1 h) välitetään viestin
  perään kerran 30 minuutissa (valinta, oletus päällä kun verkko → radio on käytössä). Kumpaankin suuntaan voi asettaa estolistan ja halutessa vain sallitut kutsut (OH2ABC, OH2ABC-7, OH2ABC-*);
  radioamatöörikutsujen tarkistus on aina päällä.
- **Täydentävä toisto (fill-in-digipiitteri)** (APRS → Asetukset → iGate ja toisto, oletus pois): toistaa paketit, joiden polun
  ensimmäinen hyppy on WIDE1-1 (lähettäjä kuultiin suoraan), muodossa `OMAKUTSU*,WIDE1*`, sekä majakan kutsun kautta
  reititetyt paketit. Viskoosi viive (0/2/5/10 s) antaa laajan alueen digin ehtiä ensin; samaa pakettia ei toisteta
  uudelleen 30 s sisällä, enintään 10–40 pakettia minuutissa ja vain radioamatöörikutsut (sama tarkistus ja estolista kuin
  iGatessa). Vaatii radion, jolle lähetys on sallittu; älä käytä yhtä aikaa TNC:n oman DIGIPEAT-toiston kanssa.
- **APRS-symbolit kuvakkeina:** majakan symboli valitaan kuvakkeista (haku, Yleiset, kaikki symbolit perus- ja
  vaihtoehtoisesta taulukosta). Vaihtoehtoisen taulukon symboleihin voi lisätä kirjaimen tai numeron (esim. iGate R&);
  ohje kertoo yleisimmät merkitykset. APRS-kartan asemat näkyvät samoilla symboleilla (valinnalla takaisin yksinkertaisiin merkkeihin).
- **APRS-asetukset kuudessa ryhmässä:** Radio ja yhteydet, Sijainti ja majakka, iGate ja toisto, Viestit, Kartta ja tasot
  sekä Hälytykset. Vasemman reunan valikossa näkyy jokaisen ryhmän tila, ja ryhmä aukeaa kortteina: kortin kytkin on
  otsikossa, ja pois päältä olevasta toiminnosta näkyy vain otsikko ja tila. Ohjeet näkyvät oikean reunan ohjepalstassa
  (kapealla näytöllä i-painikkeesta). Muutokset tallentuvat automaattisesti. Majakka ja radiolla lähetettävät viestit
  käyttävät samaa lähetyspolkua (Radio ja yhteydet → Lähetys radiolla). Sama asettelu on myös Ohjelma-, Lokit-, Winlink-,
  BrandMeister-, Syötteet-, Radiosää- ja Aktivoinnit-välilehtien asetuksissa; lokipalvelujen kytkimet tallentuvat heti.
- **Kartan jäljet ja sujuva liike:** laivoille (Laivat ▾), lentokoneille (Lentokoneet ▾) ja APRS-asemille (otsikon valikko)
  erikseen valittava jälki 5 min – 6 h. Lentokoneet liikkuvat kartalla sujuvasti viimeisimmän nopeuden ja suunnan
  mukaan (enintään 60 s havainnosta; valinnan voi ottaa pois), ja maassa olevan koneen kuvake kääntyy nokan suunnan mukaan.
- **Vain omalla vastaanottimella kuullut:** valinta valikoissa *Laivat ▾* ja *Lentokoneet ▾* näyttää kartalla vain ne laivat tai
  koneet, jotka oma vastaanottimesi on kuullut. Kun oma vastaanotin kuuntelee lentokoneita, saat verkon koneet rinnalle ottamalla
  valinnan pois; Valvonta-välilehti ja koneen kortti kertovat, kummasta lähteestä tieto tulee.
- **Radiot ja TNC:t** ([yhteensopivuustaulukko](docs/COMPATIBILITY.fi.md), ohjeet: [FTM-310 + SCU-20 Linuxilla](docs/GUIDE-FTM310-LINUX.fi.md),
  [Direwolf + Digirig](docs/GUIDE-DIREWOLF-DIGIRIG.fi.md)): yksi tai useampi radio yhtä aikaa (APRS → Asetukset → Radio ja yhteydet): **KISS TCP** (Graywolf,
  Dire Wolf; oletus `127.0.0.1:8001`), **KISS TNC sarjaportissa** (USB tai Bluetooth, esim. Mobilinkd, Kenwood TH-D74/D75
  KISS-tilassa), **Kenwood TM-D710 / TH-D72** ja **Kantronics KPC-3+** (kokeellinen: TNC kytketään KISS-tilaan
  automaattisesti), **TNC-2-tekstitila** vanhemmille Kenwoodeille ilman KISS-tilaa, esim. TH-D7, TM-D700 ja TS-2000
  (kokeellinen: ohjelma kytkee monitoroinnin päälle ja lukee kuullut paketit tekstiriveinä; lähetys valinnaisesti
  UNPROTO- ja CONV-käskyillä), **Yaesu FTM (vain vastaanotto)** – FTM-100/300/310/400/500 PC-kaapelilla (esim. SCU-20 tai
  SCU-56) DATA-liittimeen, radion valikossa COM PORT: SPEED 9600 ja OUTPUT: PACKET; ohjelma lukee radion kuulemat
  APRS-paketit eikä kirjoita radiolle mitään –, **AGWPE** (Dire Wolf, soundmodem) ja **simuloitu radio** testaukseen. Äänikortin kautta liitetylle radiolle
  käy ohjelman oma Direwolf (yllä) tai erillinen Graywolf, Dire Wolf tai NeoAPRS. Saman kaistan radioista lähettää ensimmäinen yhdistetty, jolle lähetys on sallittu.
  **Lähetys kaistoittain** (APRS → Asetukset → Radio ja yhteydet): valitse radiolle käyttö VHF, UHF, LoRa, HF tai satelliitti. Kun kaistoja on useita,
  valitset kaistoittain majakan, viestit ja lähetyspolun sekä sen, millä kaistoilla digi toistaa siellä kuullut paketit (esim. VHF:llä kuultu UHF:lle).
  Viesti lähtee kaistalla, jolla vastaanottaja kuului viimeksi. **Satelliittiradiolla** (145,825 MHz, polku ARISS) kuullut paketit menevät kartalle
  ja verkkoon; majakka, viestit ja paketin toisto maanpäälliselle kaistalle ovat oletuksena pois, eikä digi koskaan toista satelliittitaajuudelle.
  Jos radion ohjaus kertoo radion olevan 145,825 MHz:llä, majakka, digi ja iGaten lähetys odottavat.
  Tyypit on ryhmitelty sen mukaan, mitä sinulla on (radio tai TNC sarjaportissa · oma ohjelma verkossa · ilman radiota),
  ja jokaisen alla on lyhyt ohje. **Etsi radioni** käy sarjaportit läpi pelkästään kuuntelemalla (ei lähetä mitään, RTS ja
  DTR alhaalla) ja kertoo, mistä portista ja millä nopeudella tulee KISS-paketteja, Yaesu FTM:n pakettitulostetta tai tekstiä; löydetyn voi lisätä radioksi.
  **Radion ohjaus** (Hamlib) radiokohtaisesti: oma rigctld (esim. NeoAPRS:n tai flrigin rinnalla) tai BM Monitor käynnistää
  rigctld:n mallille ja CAT-portille; *Testaa* kysyy taajuuden ja moodin. Kaapeli, jonka RTS-linja avaa
  lähettimen (esim. Digirig Mobile), valitaan samassa kohdassa.
  **Radiot-valikko** (yläpalkki, 0.51) näyttää kaikki käytössä olevat radiot: tila, taajuus, moodi, signaali ja painikkeet
  BAND, V/M, MODE, APRS ja ▲▼. Radion näyttöä klikkaamalla avautuu **radiopaneeli**: HF-radiolle viisarimittari, säätönuppi,
  bandit ja muistilista, FM-radiolle etupaneeli (A/B, TONE, RPT) ja puhelimella käsiradio numeronäppäimineen. Hamlib kertoo,
  mitä radio osaa, ja muut painikkeet jäävät pois. Muistipaikat, bandien viimeisimmät taajuudet ja A/B ovat ohjelman omia.
  Paneeli ei avaa lähetintä. Radiotyyppi *Vain radion ohjaus (CAT)* on radiolle, jota ei käytetä APRS:ään (esim. HF-radio).
  **APRS-taajuudet:** jokaisella radiolla on oma muokattava lista (muistipaikat, joissa on rasti *APRS*). Valmiina on maasi
  2 metrin taajuus ja HF:llä 7,0476 USB, 10,1476 USB ja 14,103 LSB (alueen 1 ulkopuolella vain siellä käytetyt). Kun radion
  ohjaus kertoo radion olevan muualla, majakka, digi, iGaten lähetys ja viestit odottavat; toinen saman kaistan radio jatkaa
  niiden lähettämistä. Majakan asetukset ja *Kuulunko minä?* kertovat, miksi majakka odottaa, ja painike palauttaa radion
  viimeksi käytetylle APRS-taajuudelle. Majakka lähtee noin 10 sekunnin kuluttua paluusta, jos sen aika oli jo tullut. APRS-taajuudella toistinväli ja split eivät ole käytössä. Radio on
  totuus: käsin käännetty taajuus näkyy parin sekunnin kuluttua, eikä ohjelma palauta vanhaa. Taajuutta ei vaihdeta, jos
  ohjelma on lähettänyt radiolla viimeisen 5 sekunnin aikana tai radio kertoo lähettävänsä. Jos radion ohjaus ei salli vaihtoa (esim. pelkkä lähettimen avaus -silta, joka ilmoittaa kiinteän
  taajuuden), taajuus vain näytetään ja valikko kertoo syyn.
- **APRS-palvelut:** viestilomakkeen *Palvelut*-valikko täyttää vastaanottajan ja komennon alun ja kertoo, mitä lisätään:
  APRS Thursday (ANSRVR: tervehdys `CQ HOTG`, jäsenyyden jatko `K HOTG`, eroaminen `U HOTG`; kirjautuminen ilman
  yleislähetystä APRSPH:lle `HOTG`), ANSRVR-ryhmäviesti, APRS OTA (aprsota.org: `CQ`, `CHASE`, `HOST`), APSPOT (oma
  aktivointi, aktivoinnit nyt), sähköposti EMAIL-2:n kautta (enintään 67 merkkiä osoite mukaan lukien; lyhenteet; `GET` hakee
  kuittaamatta jääneet viestit) ja ohje BM Monitorin omaan bottiin radiosta.
- **Merkkilaskuri:** viestikentän yläpuolella näkyy lähetettävän tekstin pituus (yksi APRS-viesti on enintään 67 merkkiä).
  Pidempi viesti jaetaan enintään kolmeen viestiin; laskuri kertoo osien määrän (osat näkyvät vihjeenä) ja varoittaa, jos
  loppu ei mahtuisi.
- **APRS-kartta:** radioiden kuulemista paketeista.
  Kartan tasot (24 h / 7 vrk / 30 vrk): **RF-kuuluvuus** – lämpökartta siitä, mistä asemasi kuulee paketteja
  suoraan ja mistä digipiitterien kautta; **APRS-asemat** – radiolla kuultujen asemien viimeisin sijainti (iGaten radioon välittämät asemat näkyvät onttoina
  eivätkä ole mukana RF-kuuluvuudessa); **Digipiitterit** – digiä klikkaamalla näkyy sen kautta kuultu alue;
  jos radioita on käytössä vähintään kaksi, kartan voi rajata yhden radion kuulemiin paketteihin, ja *Radioiden vertailu* näyttää,
  mitä kukin radio kuuli ja mitkä asemat kuuli vain se (hyvä antennien vertailuun; sama paketti kahdella radiolla tallennetaan kerran);
  **Sääasemat** – lämpötila, tuuli, kosteus, ilmanpaine ja sade; **Objektit** – objektit ja itemit (esim. toistimet);
  **APRS-IS-asemat** – valinnainen, APRS-IS:n asemat ja objektit kotisijaintisi ympäriltä (säde asetuksissa). Verkosta saadut asemat näkyvät
  himmeinä, ja asema, jonka oma radiosi on kuullut, näkyy vain kerran radion kuulemassa paikassa. **Suodatin** (*Kaikki paketit*,
  *Suoraan kuullut*, *Digin kautta kuullut*, yksi radio tai yksi digi) koskee kaikkia APRS-tasoja: rajattuna kartalla on vain se, minkä oma
  radiosi on kuullut niin, myös sääasemista ja objekteista, ja APRS-IS-taso on piilossa. **Laivat (AIS)** – valinnainen,
  laivat kotisijaintisi ympäriltä Fintrafficin Digitrafficista (Suomi ja Itämeri, ei avainta) tai aisstream.io:sta (koko maailma, ilmainen avain);
  näytettävät alustyypit valitaan kartan yläpuolelta *Laivat*-valikosta, ja laiturissa tai ankkurissa olevat voi piilottaa.
  Laivan tiedoissa näkyy myös satamakäynti (Suomen satamat: satamassa nyt ja lähtöaika tai seuraava satama ja arvioitu saapumisaika)
  ja talvella jäänmurtajien tila (ketä avustaa) sekä avustusreitit katkoviivoina (Fintraffic Digitraffic).
  **Junat (Suomi)** – valinnainen, liikkeellä olevat junat kartan alueelta (tunnus, esim. IC 9 tai R 9871; kortissa lähtö- ja määräasema,
  nopeus ja operaattori), päivittyy 15 s välein. **Kelikamerat (Suomi ja Ruotsi)** – valinnainen, tiekameroiden kuvat (zoomaa lähemmäs).
  Fintraffic Digitraffic ja Trafikverket.
  **Säävaroitukset** – valinnainen, voimassa olevien varoitusten alueet keltaisella, oranssilla ja punaisella (katkoviiva = alkaa myöhemmin).
  Aluetta klikkaamalla näkyvät kaikki paikkaa koskevat varoitukset. Lähde on sama kuin kohdassa *Palvelut → Säävaroitukset*
  (Ilmatieteen laitos, MeteoAlarm, NWS tai Environment Canada), mutta hälytysten ei tarvitse olla päällä. Osa MeteoAlarm-maista käyttää
  aluetunnuksia: silloin ohjelma lataa aluerajat kerran MeteoAlarmin omasta tiedostosta (noin 31 Mt).
  **Lentokoneet (ADS-B)** – valinnainen, koneet kotisijaintisi ympäriltä (25–450 km) adsb.fi:stä tai adsb.lol:sta (koko maailma, ei avainta)
  tai omasta vastaanottimesta lähiverkossa (Radarcape, dump1090, readsb, tar1090) tai tietokoneen SDR-tikulta. Kuvake konetyypin mukaan (laajarunko, suihkukone, potkuriturbiini,
  helikopteri, pienkone, purjekone; koko säädettävissä), vieressä tunnus, konetyyppi ja lentopinta (esim. FL370);
  napsautus avaa kortin (korkeus, nopeus, suunta, nousu, squawk, etäisyys, *Seuraa konetta*). *Lentokoneet*-valikossa korkeussuodatin
  ja maassa olevien piilotus. Valinnainen hälytys hätäkoodeista 7700 (hätä) ja 7500 (kaappaus) sekä erikseen 7600 (radio poikki). Taulukoissa digien osuudet ja yleisimmät polut. Hälytys, kun tuttu digi tai valitsemasi asema
  (esim. iGate) hiljenee – vain silloin, kun oma vastaanotto toimii. Paketit säilytetään koneella 30 vrk.
  Karttapohja: OpenStreetMap (© OpenStreetMap contributors), tiilet haetaan ohjelman kautta omalla
  tunnisteella ja välimuistitetaan; osoitteen voi vaihtaa.
- **Offline-kartta** (APRS → Asetukset → Kartta ja tasot → Offline-kartta): lataa vektorikartta maittain (tarkkuus
  katujen ja kylien tasolle, taso 14; esim. Suomi noin 1,1 Gt, Tanska 0,3 Gt) ja valitse *Karttojen pohja (APRS-kartta ja Radiosää):
  Ladattu kartta*. Tarjolla ovat kaikki maailman maat maanosittain ryhmiteltyinä, ja maata voi hakea nimellä; suurimmat maat
  (esim. Yhdysvallat, Kanada, Venäjä, Kiina, Saksa, Ranska, Brasilia) ovat osina, ja *Näytä* rajaa kartan alueen APRS-kartalle. APRS-kartta ja Radiosään kartta toimivat silloin ilman verkkoyhteyttä myös lähiverkon puhelimilla ja tableteilla, vaalealla ja tummalla
  teemalla, ja paikannimet näkyvät valitulla kielellä, jos sellaiset ovat. Koko maailman karkea kartta (45 Mt) tulee
  aina mukaan. Kartat on koottu Protomapsin OpenStreetMap-pohjakartasta, ja ne ladataan tämän projektin
  GitHub-julkaisusta *maps*; lataus jatkuu katkoksen jälkeen, ja tiedostot tarkistetaan SHA-256-summalla.
- **APRS-IS-yhteys ja vastaanottajat:** oma APRS-IS-tunnus, passcode, palvelin, radioiden kutsut,
  viestiasetukset ja testiviesti.
- **Komennot radiosta:** ks. alempana.

![APRS-kartta ja laivat](docs/screenshot-aprs-fi.png)

### Omat laitteet ja kaverit
*BrandMeister*-välilehden alaosassa, ennen asetuksia. Osiot ovat aluksi pienennettyinä, ja otsikko kertoo tilanteen:
montako laitetta on poissa verkosta ja montako kaveria on äänessä.

**Seurattavat toistimet ja hotspotit** (ID tai haku kutsulla): tila, viimeksi nähty, pysyvät ja dynaamiset
puheryhmät, viimeisin liikenne. Hälytys, kun laite putoaa verkosta tai palaa. **BrandMeister API-avaimella**
(BrandMeister → Asetukset) omaa laitetta voi hallita: pysyvän puheryhmän lisäys/poisto, dynaamisten tyhjennys, puhelun
katkaisu ja yhteyden nollaus. Avain luodaan BrandMeister SelfCaressa.

**Kaverien tila** näkyy, kun kaverilistalla (*BrandMeister → Asetukset → Kaverilista*) on kutsuja tai DMR-ID:itä. Hälytys (työpöytäilmoitus,
äänimerkki, halutessa tekstiviesti radioon), kun kaveri avaa missä tahansa verkossa tai vain seuratuissa ryhmissä.
*Hiljaisuusaika* estää toistuvat hälytykset saman yhteyden aikana.

### Valvonta
Kaksi saraketta: **Laivat (AIS)** ja **Lentokoneet** listoina etäisyyden mukaan järjestettyinä. Laivat tulevat verkosta
(Digitraffic tai aisstream.io) ja/tai **omalta AIS-vastaanottimelta**: radio äänikortin kautta, radiotyypiksi
*Äänikortti (ohjelman oma Direwolf)* ja nopeudeksi *AIS (laivat, 9600)*. Radiosta tarvitaan 9600 bps -datalähtö
(ei kaiutinääni) ja AIS-kanava 161,975 tai 162,025 MHz. Oman vastaanottimen laivat näkyvät myös APRS-kartalla.
Laivojen suodatin *Kaikki / Laivat / Tekstiviestit / Turvalaitteet / Muut* näyttää laivat ja oman vastaanottimen kuulemat
viestit yhdessä tai erikseen. Sarake *Kuultu* kertoo, milloin laivan viimeisin viesti on kuultu (verkon laivoista sijainnin aika).
Tekstiviesteihin kuuluvat turvallisuusviestit (AIS-viestit 12 ja 14) sekä binääriviesteinä lähetetyt
kansainväliset tekstit (6 ja 8). Rivi *Vastaanotetut viestit* kertoo, mitä muuta vastaanotin on kuullut: sijainteja,
alustietoja, tukiasemia ja turvalaitteita, ja suluissa näkyy, milloin kutakin on viimeksi kuultu. *Turvalaitteet* ovat loistoja, poijuja ja muita merimerkkejä: listalla ja
kartalla näkyvät nimi, tyyppi ja tila, ja punaisella merkki, joka on pois paikaltaan tai jonka valossa on vika. *Muut*
näyttää selkokielellä esimerkiksi säätiedot, sataman liikennevalot, laituripaikat, aluetiedotteet ja tukiasemat, jos
niitä lähetetään alueellasi. Pelastushelikopterit ja -lentokoneet sekä hätälähettimet näkyvät kartalla aina, kun ne
kuuluvat. Ohjelma ei korvaa navigointilaitteita. Lentokoneiden kohdalla on hätäkoodihälytys (7700, 7500, valinnaisesti 7600).
Kun näkyvissä ovat vain oman vastaanottimen kuulemat koneet, lähteen tilalla on sarake *Kuultu*.
Valinta *Vain tekstiviestejä lähettäneet* näyttää vain koneet, joilta on tullut ACARS/VDL2-tekstiviesti; viimeisin
viesti näkyy rivillä.
**Lentokoneiden viestit (ACARS/VDL2)**: omalta SDR-vastaanottimelta lähiverkosta – acarsdec, dumpvdl2 tai vdlm2dec
lähettää JSON-viestit ohjelmalle UDP:llä (oletusportit 5550 ja 5555), tai ohjelma lukee ACARS Hub -kokonaisuuden
acars_routerin TCP-portteja (15550, 15555, 15556). Lista hakuineen, valinnaisesti vain tekstiä sisältävät viestit;
koneen viimeisimmät viestit näkyvät myös APRS-kartan lentokonekortissa. Viestit pysyvät vain tässä ohjelmassa
(muistissa, luettelossa enintään 500), niitä ei välitetä eteenpäin. Lentonumeron alla on lentoyhtiön nimi, kun tunnus on yksiselitteinen.
APRS-kartan alareunaan saa valikosta *Lentokoneet ▾* yhden, kaksi tai kolme viimeisintä viestiä; napsautus avaa koneen kartalla.
Painikkeesta *Viestilajit* valitaan, mitä viestejä näytetään (esimerkiksi vain viat tai sijaintiraportit); kartalla ja luettelolla on omat valintansa.
*Tallenna viestit tiedostoon…* on väliaikainen apuväline tulkin kehittämiseen: se tallentaa viime tuntien viestit ja merkitsee, mitkä jäivät
tulkitsematta. Viesteissä voi olla ihmisten nimiä, joten älä julkaise tiedostoa.
*Tulkki* kertoo tunnistetun viestin sisällön selkokielellä (esimerkiksi *Moottorien lentoonlähtöraportti · Helsinki → Berlin*),
ja *Näytä tiedot* avaa sen taulukkona. Tulkinta tehdään omassa selaimessa. Kaikkia viestejä ei voi tulkita, ja tulkinta voi olla
väärä, joten alkuperäinen viesti näkyy aina. Pitkä viesti näkyy lyhennettynä, ja *Näytä koko viesti* avaa loput.
Keskeneräisen viestin palat ovat samalla rivillä. Useaan viestiin jaetun pakatun tiedoston ohjelma kokoaa, kun kaikki osat on kuultu.
Koneet, jotka kertovat viestissä paikkansa, näkyvät myös kartan lentokonetasolla (violetti, paikan ikä merkissä) ja
lentokonelistalla, vaikka ADS-B ei kuuluisi. Tilarivillä näkyvät kuullut maa-asemat. Kun valinta *Vain viestit, joissa on tekstiä* on pois päältä, lista näyttää myös
VDL2-yhteyksien avaukset ja siirrot, kirjautumiset lennonjohdon tietoyhteyteen ja maa-asemien omat lähetykset. Lennonjohdon ja ohjaajien viestit (CPDLC) ja
koneiden sijaintiraportit lennonjohdolle (ADS-C) näkyvät, kun viestit tulevat SDR-tikulta
tai dumpvdl2:lta.

**Kuuluvuus suunnittain** näyttää, kuinka kaukaa oma vastaanotin kuulee eri suunnista (12 suuntaa, 24 h, 7 tai 30 päivää).
Kuviosta näkee antennin ja maaston vaikutuksen. Lähteinä ovat lentokoneet (ADS-B), lentokoneiden viestit, joissa on paikka,
laivat (AIS) ja suoraan kuullut APRS-asemat, tarvittaessa radio kerrallaan. Levylle tallentuvat vain suunta, etäisyys ja
tunti, ei koneiden eikä asemien tunnuksia. Viestien paikat luetaan, kun ohjelman sivu tai ikkuna on auki.
*Vaihdoin antennin…* merkitsee antenninvaihdon, ja ohjelma vertaa vastaanottoa ennen ja jälkeen: etäisyydet suunnittain,
kuultujen asemien määrä ja viestit tunnissa. Vertailuun otetaan samat kellonajat kummaltakin puolelta, koska liikenne vaihtelee
vuorokauden mittaan. Osion alareunassa *vastaanoton vahti* kertoo, kuuluuko yhtä hyvin kuin tavallisesti samaan kellonaikaan, ja
voi hälyttää, jos vastaanotto heikkenee selvästi (oletus pois). Se seuraa ensisijaisesti kiinteitä lähettimiä (AIS-tukiasemat,
VDL2-maa-asemat), koska ne lähettävät yhtä usein yötä päivää.
**GPS-häiriöt** kokoaa merkit siitä, että satelliittipaikannus ei toimi lähialueella: koneen ilmoittama tarkkuus heikkenee, kone
lähettää vikailmoituksen GPS:stä tai ADS-B:stä, laivan paikannus katkeaa tai sen paikka hyppää, tai oman GPS-vastaanottimen
signaali heikkenee äkisti. Kooste kertoo havainnot, ei syytä. Hälytyksen voi kytkeä päälle (oletus pois).
Välilehden alaosassa on kaikkien hälytysten loki.

### Tilastot
Puhelut tunneittain/päivittäin (14 päivän historia), eniten puhuneet, vilkkaimmat ryhmät sekä BrandMeisterin
oma historiakysely: ryhmässä kuullut asemat puhekertoineen.

![Tilastot](docs/screenshot-stats-fi.png)

### Check-in
Viikoittaisten check-in-nettien (esim. FinDMR TG 244, Viro TG 248, Worldwide TG 91) kirjaamiseen.
Aloita kierros valitsemalla netti, kierrosnumero, päivämäärä ja operaattori. Puheryhmässä avaavat asemat
tulevat listaan **saapumisjärjestyksessä, eikä lista koskaan järjesty uudelleen**: uusi avaus samalta
asemalta ei siirrä riviä, kirjattu rivi jää paikalleen himmennettynä ja lista ei vieritä itsestään
(uusista kertoo "↓ N uutta asemaa" -painike). Merkinnät: **LÄHETYS** (puhuu nyt), **päällekkäin** (avasi
toisen päälle eikä välttämättä kuulunut) ja **uusi**. Kun jo kirjattu asema lähettää uudelleen, lokin
yläpuolelle tulee ilmoitus (esim. "OH1X (NRO 5, jo kirjattu) lähettää nyt"); sitä klikkaamalla lista
vierittyy aseman riville.

Kun kuulet aseman, paina **Kuultu – kirjaa** tai kirjoita hakuun pari kutsun merkkiä ja paina Enter.
Lokinumero (NRO) annetaan kirjausjärjestyksessä. Kierroksen loki on samoissa sarakkeissa kuin FinDMR:n
kierrostaulukko: NRO, kutsu, RPT/HOTSPOT, KUNTA, Lisätietoja ja Oper. RPT/HOTSPOT ja KUNTA täytetään
BrandMeisterin laitetiedoista (toistin → tunnus ja paikkakunta, paikkakunta vain kerran; Tetra →
"TetraPack", Hyteran PoC → "POC", Yaesu Fusion → "Fusion", Open DMR Terminal → "Open DMR", muuten
"Hotspot"; maakohtaisessa netissä toisen maan asema → "Ulkomaat"), ja ne sekä Lisätietoja ovat muokattavissa. Taulukon alasvetovalikkoon
(Toistimet-data) puuttuva toistin lisätään listalle automaattisesti.

**Google-taulukko:** kun taulukon omistaja on lisännyt taulukkoon skriptin (ohjelmassa *Check-in → Google-taulukko → Ohje* on vaiheittainen ohje ja painikkeet skriptitiedostojen
kopiointiin; ks. myös [sheets/README.md](sheets/README.md)),
ylläpitäjä yhdistää ohjelman taulukkoon skriptin osoitteella ja kertakäyttöisellä parituskoodilla. Sen
jälkeen kirjaukset menevät taulukkoon heti, lokinumeron antaa taulukko ja useampi ylläpitäjä voi kirjata
samaan aikaan – kunkin ylläpitäjän kirjaukset näkyvät muillakin muutamassa sekunnissa. Jokaisella
ylläpitäjällä on oma avain (Windowsissa ja macOS:ssä käyttöjärjestelmän salasanavarastossa), pyynnöt
allekirjoitetaan, eikä taulukkoon voi kirjoittaa ilman omistajan lisäämää avainta.

Ilman taulukkoa **Kopioi uudet rivit** vie edellisen kopioinnin jälkeen kirjatut rivit leikepöydälle ilman
otsikkoriviä sarakkeisiin A–F: liitä ne Google-taulukon ensimmäiseen tyhjään riviin sarakkeeseen A. Lokin saa myös CSV-tiedostona, ja
päättynyt kierros tallentuu automaattisesti CSV:nä kansioon `checkin/`. Keskeneräinen kierros säilyy, vaikka
ohjelma käynnistettäisiin uudelleen.

### Palvelut
Jokaisella palvelulla on oma **päälle/pois-kytkin**; kaikki ovat oletuksena pois päältä. Aseta ensin
**oma sijainti** koordinaatteina (`60.17, 24.94`), lokaattorina (`KP20LE`) tai selaimen sijainnilla.

| Palvelu | Lähde | Asetukset |
|---|---|---|
| ⚡ Salamahälytys (Pohjoismaat ja Baltia) | Ilmatieteen laitos (kattaa Suomen, Ruotsin, Norjan, Tanskan, Baltian ja lähialueet) | säde, uuden hälytyksen väli (heti uudestaan, jos salamat lähestyvät yli 5 km), vain maasalamat |
| ⚠ Säävaroitukset | Ilmatieteen laitoksen CAP-varoitukset, MeteoAlarm (38 Euroopan maata), NWS / NOAA (Yhdysvallat) tai Environment Canada (Kanada) | vähimmäistaso (keltainen/oranssi/punainen), liikennesää (IL); varoitus tulee kun sijaintisi on varoitusalueella. MeteoAlarmissa valitaan maa, ja kotisijainti riittää; alueet voi halutessaan valita myös itse nimellä tai EMMA-tunnuksella. Osassa maista ohjelma lataa aluerajat kerran (noin 31 Mt) |
| ☀ Avaruussää | NOAA SWPC | Kp-raja (oletus 5), auringonpurkaukset ≥ M5, NOAA:n K-ennusteet |
| 🌌 Revontulihälytys | Ilmatieteen laitoksen magnetometrit tai NOAA:n OVATION-ennuste (koko maailma, raja %, suurin arvo 300 km säteellä) | raja nT/h (raja = mahdollisia, 2× = todennäköisiä, 4× = voimakkaita), vain pimeällä, ei täysin pilvisellä; viestissä pilvisyys |
| ☢ Säteilyvalvonta | STUK (~250 asemaa, vain Suomi) tai Safecast (vapaaehtoisten mittariverkko koko maailmassa, CC0) | raja (oletus 0,4 µSv/h = STUK:n hälytysraja), säde tai koko Suomi; Safecastissa mukana vain kahden viime tunnin kiinteiden mittarien lukemat ja hälytys säteen sisällä olevien asemien mediaanista |
| 🚧 Tieliikenne (Suomi, Ruotsi ja Liettua) | Fintraffic Digitraffic, Trafikverket (Ruotsi, valmiissa ohjelmapaketeissa) tai Via Lietuva (Liettua: tietyöt, vauriot ja rajoitukset, ei onnettomuuksia) | säde oman sijainnin tai muun pisteen ympärillä, maakunnat (Suomi), tienumerot, tiedotetyypit |
| 🛰 Satelliittien ylilennot | CelesTrak (ratatiedot), SatNOGS DB (taajuudet), SGP4-laskenta | ISS ja aktiiviset radioamatöörisatelliitit: seuraavat ylilennot suuntineen ja taajuuksineen, ISS:n näkyvät ylilennot, hälytys valituista satelliiteista (oletuksena ISS, 30 min ennen nousua, korkeuskulma ≥ 20°) |

**Satelliitit-välilehti** näyttää hälytettäviksi valitut satelliitit maailmankartalla: paikka reaaliajassa, maajälki, kuuluvuusalue, yö ja päivä sekä nimitagissa seuraava aikaväli, jolloin satelliitti on sijaintisi yhteysalueella. Klikattu satelliitti näytetään taivaskartalla (seuraavan ylilennon reitti ilmansuuntineen ja korkeuskulmineen). Karttaa voi zoomata (rulla, nipistys, +/−) ja siirtää raahaamalla, ja valittua satelliittia voi seurata. Karttapohja: Natural Earth (public domain).

Ensimmäisen tarkistuksen jälkeen hälytetään vain **uusista** tapahtumista; voimassa olevat näkyvät kortissa.
Viestit lyhennetään mahtumaan yhteen 67 merkin radioviestiin, esim.
`Tie 101 Espoo, Kalevalantie: Liikennevalot, epäkunnossa` tai
`Keltainen liikennesää: lumi/räntä, to 14–pe 12 (30 %)` ("nyt" = jo voimassa, "24" = keskiyöhön asti).
Koko teksti aukeaa ohjelmassa otsikkoa klikkaamalla.

![Palvelut](docs/screenshot-services-fi.png)

### Radiosää
- **Missä minut kuultiin** – PSK Reporterin reaaliaikaiset raportit FT8-, FT4-, JS8- ja muista digilähetyksistäsi sekä
  Reverse Beacon Networkin (RBN) CW- ja RTTY-havainnot maailmankartalla isoympyräviivoina bandin väreillä.
- **Mille bandeille keli on auki** – mitä omassa 4-merkkisessä lokaattoriruudussasi kuullaan ja mistä sieltä lähetetyt
  kuullaan (PSK Reporter) sekä mitä oman maasi skimmerit kuulevat (RBN). *Bandit nyt* -taulukossa raportit, kauimmainen
  asema ja pääsuunnat bandeittain. Suodattimet: aikaikkuna, bandit ja lähetysmuoto.
- **VHF/UHF-keli** – ohjelman oma, suuntaa antava tropoarvio kotisi ympäriltä Open-Meteon säämallista (refraktiivisuuden
  pystygradientti alimmilla painepinnoilla, ennuste 72 tuntia), NOAA:n OVATION-revontuliovaali, oma APRS-asemasi
  tropomittarina (kauimmainen suoraan kuultu verrattuna tavalliseen) sekä Kp ja revontulitaso.
- Tasot kuten APRS-kartassa (minut kuultiin, HF- ja VHF/UHF-raportit, tropoarvio, revontuliovaali, yö/päiväraja) ja
  valinnaiset hälytykset, kun 6 m, 4 m, 2 m tai 70 cm aukeaa omalta alueelta tai tropoarvio muuttuu voimakkaaksi.
- Ohjelma tilaa vain omaan kutsuusi ja lokaattoriruutuusi liittyvät raportit (PSK Reporterin MQTT-jakelu, M0LTE;
  data N1DQ) ja kirjautuu RBN:ään omalla kutsullasi; mitään ei lähetetä. RBN-asemien sijainti päätellään kutsun
  etuliitteestä maan tarkkuudella. Tarkempiin tropokarttoihin välilehdeltä on linkki Hepburnin tropoennusteeseen.

![Radiosää](docs/screenshot-propagation-fi.png)

### HF
- **Kuka kuuluu nyt** – yksi lista asemista, jotka muut ovat juuri nyt kuulleet lähialueellasi (oletus 1000 km kotisijainnista):
  puheasemat **DX-klusterista** sekä POTA- ja WWFF-aktivoinneista, CW ja RTTY Reverse Beacon Networkista, digi PSK Reporterista ja
  omasta WSJT-X:stä. Rajaus: puhe, CW tai digi, bandit, aikaikkuna, kutsu tai maa. Rivillä kuulija ja sen etäisyys, aseman
  etäisyys ja suunta, kommentti ja aktivointikohde. Kuulijan paikka tiedetään klusterissa ja RBN:ssä vain maan tarkkuudella.
- **Viritä** – yksi painike virittää CAT-ohjatun radion spotin taajuudelle oikealla moodilla (puhe LSB/USB, CW, digi radion
  datamoodilla). Jos asema kuuntelee muualla (*UP 5*, *QSX 14210*), ohjelma kytkee splitin, kun radio tukee sitä; muuten se kertoo
  lähetystaajuuden. Edellisen aseman split kytketään pois. Sama painike on Aktivoinnit-listassa. Lähetintä ohjelma ei avaa.
- **Kuuntelu SDR-tikulla** – kun tikun käytöksi on valittu *Kuuntelu* (*Ohjelma → SDR-tikku*), HF-välilehdellä on oma vastaanotin:
  taajuus, HF-bandit, 6 m, 2 m ja 70 cm sekä lajit FM, USB, LSB, CW, AM, FT8, FT4 ja muu digi. Ääni kuuluu selaimessa, myös lähiverkon muilla laitteilla.
  *Vesiputous* näyttää signaalit taajuuden ympäriltä (leveys 1 MHz, 200, 40 tai 10 kHz): napsauta signaalia, niin tikku kuuntelee sitä. FM:llä on
  kohinasalpa ja pikavalinnat maan mukaan (kutsukanavat, APRS, ISS). 2 m ja 70 cm tarvitsevat niille sopivan antennin. FT8- ja FT4-viestit
  puretaan ohjelmassa: maa, uudet maat ja bandit näkyvät heti, ja asemat tulevat myös *Kuka kuuluu nyt* -listaan ja Radiosään kartalle.
  Listan kaiutinpainike virittää tikun aseman taajuudelle, ja tikun voi valita myös listan *Radio*-valikosta (vain vastaanotto). Lyhytaallot tarvitsevat HF-antennin ja tikun, jossa on HF-tulo (esim. RTL-SDR
  Blog V3 tai V4 tai DX Patrol); muut tikut kuulevat vain yli 24 MHz:n taajuudet (12 m, 10 m ja 6 m).
  Airspy R2 ja Mini tarvitsevat lyhytaalloille SpyVerter-muuntimen, jonka siirto otetaan huomioon itsestään. Tietokoneen kellon pitää olla oikeassa.
- **SDR-tikku WSJT-X:n, JTDX:n ja JS8Callin vastaanottimena** – ohjelma soittaa tikun äänen virtuaaliseen äänikaapeliin (Linuxissa
  ohjelma luo sen itse, Windowsissa [VB-CABLE](https://vb-audio.com/Cable/), macOS:ssä [BlackHole 2ch](https://existential.audio/blackhole/)),
  ja digiohjelma vaihtaa taajuutta radiotyypillä *Hamlib NET rigctl* osoitteessa 127.0.0.1:4542. Asetukset näkyvät HF-välilehdellä. Tikulla ei voi lähettää.
- **Tarvitsen vielä** – uusi maa, uusi bandi ja uusi laji (puhe, CW, digi) merkitään oman lokisi perusteella; valittavissa myös *ei
  vielä vahvistettu*. Hälytys uudesta maasta tai bandista on valinnainen (enintään kerran 12 tunnissa samasta, enintään kuusi tunnissa).
- **Kirjaa** avaa lokilomakkeen valmiiksi täytettynä, ja **↺ radiosta** hakee taajuuden ja tilan radiosta mihin tahansa yhteyteen.
- **Ilmoita asema DX-klusteriin** – oma ilmoitus vain painikkeesta; ohjelma näyttää solmun vastauksen. Osa solmuista vaatii rekisteröitymisen.
- **DX-klusteri** (HF → Asetukset): valmis luettelo solmuista tai oma osoite. Kirjautuminen omalla kutsulla, eikä ohjelma lähetä
  klusteriin mitään itsestään. Oletuksena pois päältä.

### Aktivoinnit
- **Äänessä nyt** – POTA- (Parks on the Air) ja WWFF-aktivoinnit (World Wide Flora & Fauna) listana: aika, ohjelma,
  kutsu, kohde, taajuus, moodi sekä etäisyys ja suunta kotoa. Suodattimet: alue (kotimaa, enintään 500 km, enintään 1500 km,
  oma säde kilometreinä tai koko maailma), ohjelmat, bandit ja moodit. Kotimaa päätellään kotisijainnista, joten ohjelma toimii missä maassa
  tahansa. Kaverit-listan asemat näkyvät aina.
- **Suunnitellut** – POTA- ja WWFF-aktivoijien ennakkoilmoitukset seuraavalle kahdelle vuorokaudelle valitulta alueelta,
  etäisyys ja suunta mukana. Kohteen sijainti tulee POTAn puistotiedoista tai aiemmista spoteista; jos sijaintia ei
  tiedetä, näytetään kotimaan kohteet.
- **Aktivoijat APRS-kartalla** – APRS-kartan taso *Aktivoijat (POTA, WWFF)* näyttää lipulla aseman, jolla on käynnissä
  oleva tai 12 tunnin sisällä alkava aktivointi ja jonka APRS-sijainti on kuultu radiolla tai APRS-IS:stä (ohjelma lisää
  kutsut APRS-IS-suodattimeen). Katkoviiva näyttää matkan kohteeseen. Valinnainen hälytys, kun aktivoija saapuu
  kohteeseen (alle 2 km kohteen pisteestä).
- **Oma aktivointi (aktivointiavustaja)** – kentällä ohjelma ehdottaa lähintä POTA-puistoa ja WWFF-kohdetta
  GPS-sijainnista (ilman GPS:ää kotisijainnista) 2–25 km:n säteeltä; vahvistat tai valitset toisen, ja SOTA-huipun annat
  käsin (SOTAn tietojen käyttö vaatii SOTAn hyväksynnän, joten huippuja ei tunnisteta). Aktivoinnin aikana lokiin
  kirjatut yhteydet saavat omat kohteesi (ADIF `MY_POTA_REF`, `MY_WWFF_REF`, `MY_SOTA_REF`) ja GPS:n lokaattorin, ja
  laskuri näyttää etenemisen (POTA 10 yhteyttä UTC-päivän aikana, WWFF 44 yhteensä, SOTA 4). Yksi *Ilmoita*-painallus
  lähettää oman ilmoituksen POTAan ja WWFF:ään sekä APRS-objektin (kohde, taajuus ja moodi) majakan reitillä; aktivoinnin
  lopetus poistaa objektin. Kohdeluettelot (POTAn puistot sijaintisi ja kotisi maasta api.pota.app:sta, WWFF-hakemisto
  wwff.co:sta) ladataan vain *Päivitä kohdeluettelot* -painikkeella, minkä jälkeen ne toimivat ilman verkkoa.
- **Ilmoita oma aktivointi** – POTA-aktivoinnin voi ilmoittaa **suoraan POTAan** (POTAn lupa) ja WWFF-aktivoinnin
  **suoraan WWFF:ään** (WWFF Spotline, ohjelman oma avain valmiissa asennuspaketeissa): ohjelma tarkistaa kohteen,
  näyttää sen nimen ja lähettää ilmoituksen omalla kutsullasi (enintään kerran minuutissa). WWFF:n koeilmoituksen WWFF
  tarkistaa julkaisematta. WWFF-aktivoinnin voi lisätä myös **suunniteltuna** WWFF:n agendaan (Ajankohta: Suunniteltu;
  alku paikallisena aikana, kesto, bandi, moodi ja PIN-koodi, jolla ilmoitusta voi muokata WWFF:n sivuilla). Vaihtoehtona ja SOTA-aktivoinneille lomake (ohjelma, kohde, taajuus, moodi, kommentti) lähettää APRS-viestin
  [APSPOT](https://apspot.radio/)-palvelulle, joka julkaisee ilmoituksen POTA-, WWFF- ja SOTA-ilmoituksiin
  (pota.app, parksnpeaks.org, SOTAwatch). Vaatii rekisteröitymisen kohdepalveluun; APSPOTin vastaukset näkyvät
  lomakkeen alla. Koeilmoitus ei julkaise mitään. APRS-viestien Palvelut-valikossa on samat APSPOT-komennot.
- **Hälytykset** – kun kaveri aloittaa aktivoinnin, uudesta aktivoinnista suodattimilla tai suunnitellusta aktivoinnista
  vuorokautta ennen; työpöydälle, puhelimeen ja halutessa radioon APRS-viestinä.
- **Lokiin yhdellä napsautuksella** – rivin napsautus avaa yhteyden kirjauksen kutsu, bandi, taajuus, moodi ja kohde
  valmiina. Lokilomake täyttää kohteen myös, kun kirjoitat aktivoivan aseman kutsun. Kohde viedään ADIFiin
  (POTA_REF, WWFF_REF, SOTA_REF).
- **JOTA-JOTI** – partiolaisten radioviikonlopun päivät, muistutus viikkoa ennen ja alkaessa sekä viikonlopun yhteyksien
  merkintä lokiin (CONTEST_ID=JOTA).
- Välilehden merkki kertoo uusien aktivointien määrän valituilla suodattimilla (★ = mukana kaveri).
- Aktivoinnit näkyvät myös Radiosään kartalla omana tasonaan. SOTA ei ole mukana: SOTAn rajapinnan käyttöehdot
  vaativat ennakkohyväksynnän.

### Työkalut

- **Toistimet ja majakat** Suomesta SRALin avoimesta luettelosta (automatic.sral.fi): puhetoistimet, majakat, APRS-digit,
  ATV-toistimet ja dataverkon asemat. Suodattimet (tyyppi, bandi, moodi, etäisyys kotoa tai GPS:stä, vain QRV, haku),
  lista etäisyyden mukaan (taajuus, siirto, pääsy kuten CTCSS tai DMR:n värikoodi, moodi, suunta) ja kartta.
  Luettelo haetaan enintään kerran vuorokaudessa ja säilytetään koneella. Samat asemat ovat APRS-kartan tasona,
  ja autonäkymä voi näyttää kolme lähintä toistinta (Ohjelma → Autonäkymä).
  Suodatetun listan FM-asemat saa CHIRP-osion valintoihin.
- **CHIRP – radion ohjelmointi**: hae toistimet RepeaterBookista alueelta, jonka valitset (Pohjois-Amerikan
  ulkopuolella maa, Yhdysvalloissa osavaltio; rajaus paikkakunnalla, kutsulla tai taajuudella), suodata tuloksia, merkitse kanavat ja tee niistä CHIRP-tiedosto oman radiosi ohjelmointiin. Haku
  tarvitsee oman RepeaterBook-tunnuksesi (rbuapp_…), jonka luot RepeaterBookin API Apps -sivulla; se tallennetaan
  salasanavarastoon. RepeaterBookin ehtojen mukaan haut tehdään vain käsin, tulokset pysyvät ohjelman muistissa enintään
  24 tuntia, enintään 20 hakua vuorokaudessa, eikä RepeaterBookin tietoja näytetä kartalla, läheisyyshaussa eikä
  autonäkymässä. Lisävalintana Suomen toistimet SRALin luettelosta samaan tiedostoon. Vain analogiset FM-kanavat.
  Data courtesy of RepeaterBook.com.
- **Näköyhteys**: maastoprofiili omalta asemalta toistimelle tai mihin tahansa pisteeseen (Open-Meteon korkeusmalli,
  maan kaarevuus k = 4/3 ja 1. Fresnel-vyöhyke): vapaa / Fresnel-vyöhyke osin estynyt / maasto estää, este ja
  vapaan tilan vaimennus. Toistimen antennikorkeus tulee SRALista; toistimen tiedoista pääsee suoraan laskentaan.
- **APRS-digikattavuus** (APRS-välilehdellä, ennen asetuksia): SRALin rekisteröidyt APRS-digit verrattuna omalla radiolla kuultuun (toistaa / kuuluu
  mutta ei toistoja / ei kuultu) 7 tai 30 vrk:n ajalta.
- **Lokaattorilaskin**: lokaattori (4/6/8 merkkiä) ↔ koordinaatit, etäisyys ja suunta kahden pisteen välillä.
- **BrandMeister-tila toistinlistassa**: DMR-toistimen kohdalla näkyy, onko se nyt yhteydessä BrandMeisteriin
  (BrandMeister Suomen laitelista SRALin kautta) ja milloin sen kautta on viimeksi ollut liikennettä seuraamissasi
  puheryhmissä. Sama merkki näkyy autonäkymän lähimmissä toistimissa.
- **openSPOT-hotspotit** (SharkRF openSPOT, openSPOT2, openSPOT3): laitteen tila (yhteystapa ja puheryhmä/reflektori,
  RSSI, akku ja Wi-Fi), puheluloki talker aliaksineen, pikakutsu puheryhmään (myös laitteeseen tallennetut),
  asetusprofiilin vaihto, DMR-tekstiviestit ja aktiivisen profiilin varmuuskopio. Laite lisätään osoitteella ja
  web-liittymän salasanalla (salasanavarastoon); laitteen pitää olla samassa lähiverkossa. openSPOT3 sallii yhden
  yhteyden kerrallaan: kun avaat sen web-liittymän, ohjelma irrottautuu ja yhdistää uudelleen vasta *Yhdistä uudelleen* -painikkeesta.
  openSPOT3:lla lisäksi APRS-viestit laitteen oman APRS-yhteyden kautta, POCSAG-hakulaiteviestit laitteen omalla
  lähettimellä (jono ja DAPNET-yhteyden tila näkyvät) ja varmuuskopion palautus muuhun kuin käytössä olevaan profiiliin
  (varmuuskopiossa ei ole salasanoja). openSPOTin APRS-viestit ja DMR-tekstiviestit näkyvät myös APRS-välilehden viesteissä,
  ja niihin voi vastata saman laitteen kautta (*Lähetystapa*). Autonäkymässä näkyy hotspotin tila (yhteys, puheryhmä, akku, äänessä).
- **DAPNET**: hakulaiteviesti DAPNET-verkon (hampager.de) lähettimiltä omilla DAPNET-tunnuksillasi (Työkalut → openSPOT → DAPNET;
  salasana salasanavarastoon). Lähetys vain Lähetä-painikkeesta ja vahvistuksen jälkeen, enintään kerran 10 sekunnissa.
- **Muuntimet**: teho (W, dBm, dBW), signaalitaso (dBm, µV, S-yksiköt HF ja VHF/UHF), SWR ↔ paluuvaimennus ↔
  heijastuskerroin, aallonpituus sekä dipolin ja ¼λ-antennin mitat.
- Radiosään kartalla on taso **Majakat (SRAL)**: suomalaiset majakat ja onko niitä kuultu PSK Reporterin tai RBN:n
  raporteissa (vihreä = kuultu valitulla aikaikkunalla).

### Syötteet
RSS-, Atom- ja JSON Feed -syötteet (esim. BrandMeisterin uutiset, SRAL): uuden uutisen otsikko lähetetään
radioon APRS-välilehdellä asetetuille vastaanottajille. Syötteiden tila; syötteet ja viestiasetukset ovat välilehden alimpana Asetukset-osiossa. Lähetetyt viestit näkyvät APRS-välilehden Viestilokissa (kartan alla).
Kullakin syötteellä on **etuliite** (näkyy viestin alussa), **osoite** ja valinnainen **komento**: kun lähetät radiosta
Brandmeisterin numeroon 244999 yksityisviestin `<oma APRS-IS-tunnus> <komento>`, ohjelma vastaa syötteen uusimmalla
otsikolla (vaatii *APRS → Asetukset → Viestit → Komennot radiosta → Vastaa komentoihin*; `OHJE` listaa komennot).
Viestit lähtevät vain, kun APRS-IS-lähetys on päällä (kytkin *APRS → Asetukset → Radio ja yhteydet → APRS-IS-yhteys*).

### Winlink
Winlink-sähköposti ilmaisen **Pat**-ohjelman kautta ([getpat.io](https://getpat.io/)). Pat hoitaa Winlink-tilin ja yhteydet
(internet/telnet, packet, ARDOP, VARA); Winlink-välilehti käyttää Patin web-rajapintaa (`pat http`, oletus
`http://localhost:8080`):
- **Saapuneet, Lähtevät, Lähetetyt ja Arkisto**, viestin luku (liitteet ladataan tiedostoina), **uusi viesti** ja **vastaus**,
  arkistointi ja poisto.
- **Hae posti nyt** lähettää lähtevät ja hakee saapuneet Patin yhteysaliaksella (oletus `telnet`). Painikkeen vierestä
  voi valita minkä tahansa Patin aliaksen, esim. Patiin asetetun packet-yhdyskäytävän tai HF-aseman (ARDOP/VARA):
  radiotie, taajuus ja radion ohjaus asetetaan Patissa. Halutessa automaattinen haku 30 min – 12 h välein; jos yhteys
  kulkee radiolla, ohjelma varoittaa, että automaattinen haku lähettää ilman valvontaa.
- **Hälytys uudesta viestistä**: työpöytäilmoitus ja *Tekstiviesti radioon* (`Winlink: <lähettäjä> - <otsikko>`).
- **Sähköpostiosoite** näkyy kutsun alla (`KUTSU@winlink.org`, kopiointipainike). Internetistä tuleva posti menee perille,
  jos lähettäjä on Winlink-tilin sallittujen lähettäjien listalla tai otsikko alkaa `//WL2K`.
- **Gateway-valvonta** omalle Winlink-gatewaylle (RMS) Winlink-välilehden alaosassa: Winlinkin ohjeet edellyttävät gatewaylta jatkuvaa toimintaa ja
  päivittäistä seurantaa. Gatewayn tila näkyy osion otsikossa, ja Winlink-välilehteen tulee merkki, jos gateway lakkaa raportoimasta. BM Monitor hakee Winlinkin gateway-listan Patin kautta (oletus tunnin välein) ja näyttää, onko
  gateway listalla, milloin se on viimeksi raportoinut ja sen kanavat. Hälytys (työpöytä ja halutessa radioon), kun
  gateway ei ole raportoinut asetettuun aikaan (3–24 h, oletus 4 h) tai putoaa listalta, ja ilmoitus, kun se toimii taas.
  Kutsu SSID:n kanssa (`OH2ABC-10`) tai peruskutsu (kaikki sen gatewayt). Gateway itse ajetaan sille tehdyllä ohjelmalla
  (RMS Packet, BPQ32/LinBPQ). Oman packet-gatewayn perustaminen (luvat, Winlinkin hyväksyntä, laitteet ja ohjelmat):
  [docs/WINLINK-GATEWAY.fi.md](docs/WINLINK-GATEWAY.fi.md).
- **Radioyhteydet lokiin** (*Winlink → Asetukset → Loki*, oletuksena päällä): onnistuneet packet-, ARDOP-, VARA- ja
  PACTOR-yhteydet gatewayhin luetaan Patin tapahtumalokista (`eventlog.json`) Loki-välilehdelle – gatewayn kutsu, aika,
  taajuus ja tila (ADIF: PKT, ARDOP, DYNAMIC/VARA HF, PAC). Telnet-yhteyksiä ei kirjata. Toimii, kun Pat on samalla
  koneella.
- **Radiokomento** `WL` / `WL HAE` APRS-viestinä ohjelmalle: lukemattomien määrä tai postin haku Patin oletusyhteydellä
  (vain oma kutsu, ks. Radiokomennot).
- **Radioyhteydet** (*Winlink → Asetukset → Radioyhteydet*): packet (Direwolf tai soundmodem AGWPE-portilla, Kenwoodin
  TNC), ARDOP (ardopcf), VARA HF, VARA FM ja PACTOR. Jokaiselle yhteydelle nimi, tyyppi, kohde (gateway tai toinen asema;
  packetissa myös digipiitterin kautta, `OH2DIG/OH2ABC`) ja halutessa taajuus. *Valitse gateway…* näyttää Winlinkin
  listalta lähimmät tämän tyyppiset gatewayt etäisyyksineen. BM Monitor kirjoittaa asetukset Patiin (Patin oma asetus-
  ja uudelleenlatausrajapinta) ja luo jokaiselle yhteydelle Patin aliaksen; käyttäjän omiin Patin aliaksiin ei kosketa.
  Modeemiohjelma (Direwolf, ardopcf, VARA) ajetaan erikseen, ja *Testaa* kertoo, vastaako se.
  **Radion ohjaus** (Hamlib): oma rigctld (esim. NeoAPRS:n tai flrigin rinnalla) tai BM Monitor käynnistää rigctld:n valitulle
  radiomallille ja CAT-portille. *Testaa* kysyy radiolta taajuuden ja moodin (”Radio vastaa: 14.1070 MHz PKTUSB”). Kun
  yhteydellä on taajuus, Pat vaihtaa radion taajuuden yhteyden ajaksi ja palauttaa sen. Radiolla lähetetään vain, kun
  käynnistät haun itse (automaattisesta hausta varoitus). Huom: NeoAPRS:n sisäinen Direwolf ei avaa AGW-porttia muille
  ohjelmille – packet-Winlinkiä varten tarvitaan oma Direwolf (NeoAPRS:iin silloin radiotyyppi *Your own Direwolf*).
- **Sijaintiraportti** Winlinkiin (*Lähetä sijainti* tai automaattisesti kerran vuorokaudessa): kotisijainti
  6-merkkisen lokaattoriruudun keskipisteenä (oletus), 4-merkkisenä tai tarkkana, sekä kommentti. Raportti lähtee
  seuraavalla postin haulla, ja Winlink näyttää sen julkisesti kartallaan.
- **Patin tila**: onko Pat asennettu (jos ei, linkki getpat.io-sivulle; Ubuntu/Debian `sudo apt install pat`, komento
  `pat-winlink`) ja käynnissä, **Käynnistä Pat** -painike sekä valinta *Käynnistä Pat automaattisesti BM Monitorin mukana*.
  Linuxissa käytetään systemd-käyttäjäpalvelua `pat-http`, jos sellainen on:

```ini
# ~/.config/systemd/user/pat-http.service   (systemctl --user enable --now pat-http)
[Service]
ExecStart=/usr/bin/pat-winlink http --addr localhost:8080
Restart=on-failure
[Install]
WantedBy=default.target
```

Patin rajapinnassa ei ole salasanaa, joten Pat kuuntelee vain omaa konetta; lähiverkon laitteet käyttävät Winlinkiä
BM Monitorin kautta sen käyttöoikeuksilla (Patin käynnistys ja osoitteen muutos vain omalta koneelta). Välilehti on
piilossa koneilla, joilta Patia ei löydy (näkyviin *Ohjelma → Ulkoasu*). Patin rajapinta on sisäinen eikä virallisesti
dokumentoitu; toteutus Pat 1.0:n mukaan.

### Asetukset ja Ohjelma
Toimintojen asetukset ovat kunkin välilehden alimmassa, pienennettävässä **Asetukset**-osiossa:
- **BrandMeister:** seurattavat puheryhmät, lyhyiden avausten ohitus, CSV-loki, oma kutsu ja BrandMeister API-avain.
- **APRS:** radiot ja TNC:t, APRS-viestit radiolla, APRS-IS-yhteys ja vastaanottajat, komennot radiosta.
- **Syötteet:** syötteet ja viestit radioon.
- **Lokit:** oma asema, oletustila ja tunnistus, QRZ Logbook, eQSL, HamQTH.

**Ohjelma**-välilehdellä ovat **kieli**, **Ulkoasu** (teema: vaalea, tumma tai käyttöjärjestelmän mukaan; kello
yläpalkissa – paikallinen aika ja UTC, halutessa sekunnit;
käyttöliittymä omassa ikkunassa tai selaimessa; **näytettävät välilehdet**), **päivitykset** (*Mitä uutta?* näyttää version uudet ominaisuudet ja korjaukset; testiversioissa jokaisen
betan edellisen vakaan jälkeen, ja saatavilla olevan päivityksen muutokset ennen asennusta) sekä palaute, vikailmoitukset ja
**Sulje ohjelma**. Käyttämättömät välilehdet voi piilottaa; niiden toiminnot jatkavat taustalla, ja Ohjelma-välilehti on aina näkyvissä.

- **Signaalin reitti** (Ohjelma → Signaalin reitti) – elävä kaavio omasta asemasta: radiot ja laitteet, ohjelma sekä verkot
  ja palvelut. Liikkuva piste on paketti, ja katkennut yhteys näkyy punaisena katkoviivana ja ✕-merkkinä syyn kanssa.
  Osaa klikkaamalla pääset sen asetuksiin. Vain käytössä olevat osat näkyvät.
- **Kuulunko minä?** (Ohjelma → Kuulunko minä?) – kuka on kuullut omat lähetyksesi viimeisen vuorokauden tai viikon aikana.
  *APRS:* mitkä digit toistivat pakettisi ja mikä iGate vei ne verkkoon, etäisyydet ja osuus kuulluista lähetyksistä asemittain.
  *DMR:* viimeisimmät omat lähetykset BrandMeisterissä ja signaalin laatu (RSSI, BER), jos toistin tai hotspot ilmoittaa sen; muuten
  tieto otetaan omalta openSPOTilta, jos sellainen on käytössä. *HF ja digimoodit:* PSK Reporterin ja RBN:n raportit bandeittain
  viimeisen 6 tunnin ajalta (vaatii Radiosään). Näkymä ei lähetä mitään. APRS-IS välittää samasta paketista vain ensimmäisen kopion,
  joten kaikkia kuulleita iGateja ei näe, ja lähetys on voinut kuulua, vaikka siitä ei ole tietoa.
- **Asennuksen tarkistus** (Ohjelma → Asennuksen tarkistus) – käy läpi käytössä olevat toiminnot ja kertoo selvällä
  kielellä, mikä puuttuu ja miten sen korjaa, sekä linkin oikeaan asetukseen: oma kutsu ja kotisijainti, BrandMeister-,
  APRS-IS- ja internetyhteys, koneen kello (ero GitHubin palvelimen aikaan; FT8 vaatii alle sekunnin), salasanavarasto,
  levytila, radiot (yhteys, kuullut paketit, äänitaso), kaikkien radioiden ohjaus (Hamlib), Direwolf, Pat, lokipalvelut, WSJT-X, GPS, openSPOT,
  AIS/ADS-B/ACARS sekä palvelujen ja syötteiden virheet. Pois päältä olevia toimintoja ei tarkisteta. Korjattavien
  määrä näkyy Ohjelma-välilehden merkissä, ja tarkistuksen tulos on mukana tukipaketissa.
- **Ohje ja vianetsintä** (välilehtirivin oikean reunan **?**-painike, ⋯-valikko tai <kbd>?</kbd>-näppäin) – *Mistä löydän…?*
  hakee ohjelman asetuksista ja ohjeteksteistä valitulla kielellä ja vie suoraan asetukseen (avaa välilehden ja osion ja
  korostaa kentän). *Vianetsintä* sisältää valmiita aiheita, kuten *Viestit eivät tule radioon*, *Radio ei lähetä*,
  *iGate ei välitä* tai *Päivitys ei onnistu*: kukin tarkistaa ohjelman nykyisen tilan (yhteydet, asetukset, viimeisimmät
  virheet) ja näyttää, mikä on kunnossa ✅, mikä vialla ❌, sekä linkin oikeaan asetukseen. Kaikki toimii paikallisesti
  ilman tekoälyä; mitään ei lähetetä verkkoon.
- **Varmuuskopiot** (Ohjelma → Varmuuskopiot) – ohjelma ottaa asetuksista ja yhteyslokista kopion kerran vuorokaudessa,
  jos jokin on muuttunut, sekä ennen päivitystä. Talteen jää seitsemän uusinta kopiota ja yksi kuukaudessa puolen vuoden
  ajalta. Kopiossa on myös loki ADIF-muodossa. Asetukset tai lokin voi palauttaa luettelosta; nykyisestä lokista ohjelma
  tekee ensin oman kopion. Kopion voi tallentaa lisäksi omaan kansioon (toinen levy, verkkolevy tai pilvikansio) ja viedä
  toiselle koneelle. *Asetukset tiedostoon* tallentaa vain asetukset. Avaimia ja salasanoja (BrandMeister API-avain,
  APRS-passcode, lokipalvelujen avaimet) ei kirjoiteta kopioihin, ja palautus säilyttää nykyiset. Vain ohjelman omalla koneella.
  Jos asetustiedosto tai loki on rikki esimerkiksi sähkökatkon jälkeen, ohjelma ottaa käynnistyessään käyttöön edellisen
  ehjän version ja kertoo siitä.
- **Selainkäyttö lähiverkossa** (Ohjelma → Selainkäyttö lähiverkossa, oletus pois) – ohjelmaa voi käyttää puhelimella,
  tabletilla tai toisella koneella kotiverkossa. Etälaitteelta kirjaudutaan salasanalla (vähintään 8 merkkiä);
  käyttöoikeudeksi *Täysi käyttö* tai *Vain katselu*. Etälaitteelta ei voi koskaan sulkea tai päivittää ohjelmaa,
  muuttaa avaimia, salasanoja, palvelin- ja syöteosoitteita tai näitä asetuksia eikä ladata palautteen lokipakettia.
  Sivulla näkyvät kaikki koneen osoitteet sovittimen nimen kanssa (virtuaali- ja VPN-sovittimet merkittyinä, myös
  *koneen-nimi.local*) ja QR-koodi kullekin. Kirjautuminen säilyy ohjelman uudelleenkäynnistyksen ja päivityksen yli
  30 päivää; *Kirjaa etälaitteet ulos* tai salasanan vaihto mitätöi kaikki kirjautumiset. Salasanan sijaan laitteen
  voi yhdistää myös hyväksymällä: kirjautumissivun *Pyydä hyväksyntä ohjelman koneelta* näyttää nelinumeroisen koodin,
  ja ohjelman omalle koneelle tulee kysymys samalla koodilla (Salli / Hylkää). Pyyntö vanhenee kahdessa minuutissa,
  ja yhdeltä osoitteelta voi tehdä enintään viisi pyyntöä kymmenessä minuutissa. Windowsissa sivu näyttää
  palomuurin tilan ja painikkeen *Salli palomuurissa* (pyytää järjestelmänvalvojan luvan; sääntö kattaa myös salatun
  portin). Jos portti vaihdetaan, sivu tarjoaa *Päivitä palomuurisääntö* -painiketta, joka korvaa vanhan säännön.
  Ohjelma kuuntelee myös IPv6:lla, ja koneen pysyvät IPv6-osoitteet näkyvät listassa merkinnällä IPv6. Yhteys on salaamaton
  HTTP – älä avaa porttia reitittimestä internetiin.

  **Sovellukseksi kotiruudulle:** iPadilla ja iPhonella Safarissa *Jaa → Lisää Koti-valikkoon*, Androidilla Chromessa
  *⋮ → Asenna sovellus*. Kuvakkeesta (nimi *HAM Monitor*) ohjelma aukeaa koko ruudulle ilman selaimen palkkeja, näytön
  reunat ja kosketusnäytön koot huomioiden. Kotiruudun sovellus kirjautuu kerran erikseen. Puheryhmän kuuntelu
  kulkee lähiverkon laitteilla ohjelman kautta (iPadin Safari ei saa suoraa yhteyttä Hoselineen).

  **Ilmoitukset puhelimeen ja tablettiin (Web Push):** *Ohjelma → Ilmoitukset puhelimeen ja tablettiin → Ota ilmoitukset
  käyttöön tällä laitteella*. Ohjelma lähettää samat ilmoitukset kuin työpöytäilmoitukset (palvelujen hälytykset;
  kaverit ja laitteet, kun *BrandMeister → Asetukset → Kaverilista → Työpöytäilmoitus* on valittu; APRS-viestit, kun *Työpöytäilmoitus uudesta
  APRS-viestistä* on valittu) myös silloin, kun sivu tai sovellus on suljettu. Vaatii salatun yhteyden (HTTPS, alla);
  iPadilla ja iPhonella ilmoitukset toimivat vain Koti-valikkoon lisätyssä sovelluksessa (iPadOS/iOS 16.4 tai uudempi).
  Laitekohtaisesti voi valita hälytykset ja APRS-viestit, lähettää testi-ilmoituksen ja poistaa laitteen. Ilmoitukset
  kulkevat laitteen valmistajan ilmoituspalvelun (Apple, Google, Mozilla) kautta päästä päähän salattuina (RFC 8291);
  ohjelman pitää olla käynnissä.

  **Hiljaiset tunnit:** *Ohjelma → Hiljaiset tunnit* mykistää hälytykset valitsemaksesi ajaksi (esim. 22.00–7.00): ei
  ilmoituksia, ääntä eikä tekstiviestejä radioon. Hälytykset jäävät hälytyslistaan 🌙-merkillä, ja tuntien päätyttyä tulee
  yksi yhteenveto. Punaiset säävaroitukset tulevat läpi aina. Muut hälytykset, myös säteilyhälytys ja lentokoneiden
  hätäkoodit, odottavat. Sinulle osoitetut APRS-viestit ja autonäkymän puhe toimivat normaalisti.

  **Salattu yhteys (HTTPS, valinnainen):** ohjelma luo oman paikallisen varmentajan (config-kansion `tls`, voimassa
  10 vuotta) ja palvelinvarmenteen koneen osoitteille ja nimille; salattu portti on lähiverkkoportti + 1 (oletus 8767),
  ja salaamaton osoite ohjaa siihen. Varmentaja ladataan laitteelle osoitteesta `http://<kone>:8766/bmmonitor-ca.crt`
  (QR-koodi sivulla) ja merkitään luotetuksi – iPadissa ja iPhonessa *Asetukset → Profiili ladattu → Asenna* ja
  *Yleiset → Tietoja → Varmenteiden luotettavuusasetukset*. Sivulla näkyy varmentajan SHA-256-sormenjälki
  tarkistusta varten. Varmenne uusitaan itsestään, kun koneen osoitteet muuttuvat. Varmentaja kelpaa vain tähän
  ohjelmaan, ja sen yksityinen avain pysyy tällä koneella.

  **Kodin ulkopuolelta (Tailscale):** asenna [Tailscale](https://tailscale.com/download) ohjelman koneeseen ja
  iPadiin tai puhelimeen samalla tilillä (ilmainen henkilökohtaiseen käyttöön). Ohjelma tunnistaa Tailscalen
  (`tailscale status`), näyttää koneen Tailscale-osoitteen (100.x.x.x) ja Tailscale-nimen (MagicDNS) osoitelistan
  alussa QR-koodeineen ja lisää ne salatun yhteyden varmenteeseen – varmentajaa ei tarvitse asentaa uudelleen. Lisää
  kotiruudun sovellus Tailscale-osoitteesta: sama kuvake toimii kotona ja muualla, kun Tailscale on laitteessa päällä
  (kotiruudun sovellus on sidottu osoitteeseen, josta se lisättiin; ota ilmoitukset uudelleen käyttöön uudessa
  kuvakkeessa). Ohje näkyy myös ohjelmassa: *Ohjelma → Selainkäyttö lähiverkossa → Käyttö kodin ulkopuolelta*.
  Ilmoitukset tulevat minne tahansa ilman Tailscaleakin. Älä avaa porttia reitittimestä internetiin.

### Aina päällä oleva kone (Linux, Raspberry Pi)

Hälytykset, lähiverkkokäyttö ja gateway-valvonta toimivat parhaiten, kun ohjelma on käynnissä koko ajan. Linux-koneella
tai Raspberry Pi:llä ohjelman voi ajaa systemd-käyttäjäpalveluna ilman näyttöä:

1. Asennus: x86_64-koneelle julkaisun `MonitorForBrandMeister-<versio>-linux-x86_64.tar.gz`, Raspberry Pi 4/5:lle
   (64-bittinen Raspberry Pi OS) `…-linux-arm64.tar.gz` (mukana Direwolf ja SDR-purkuohjelmat); muille Python-paketti: `python3 -m venv ~/bmm && ~/bmm/bin/pip install monitor_for_brandmeister-<versio>-py3-none-any.whl`.
2. Palvelu `~/.config/systemd/user/bmmonitor.service`:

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

   (tar-paketilla `ExecStart=%h/monitor-for-brandmeister/monitor-for-brandmeister --browser --no-browser`)
3. `systemctl --user daemon-reload && systemctl --user enable --now bmmonitor` ja, jotta palvelu käynnistyy ilman
   kirjautumista, `sudo loginctl enable-linger $USER`.
4. Asetukset tehdään selaimella: ensin koneella itsellään (`http://localhost:8765`) tai SSH-tunnelilla
   (`ssh -L 8765:localhost:8765 pi@raspberrypi.local`), sitten lähiverkkokäyttö päälle.
5. Kodin ulkopuolelta: **Tailscale** (tai muu VPN) koneeseen ja puhelimeen (ks. *Kodin ulkopuolelta* yllä); ohjelma näkyy Tailscale-osoitteessa
   lähiverkkoportissa. Älä avaa porttia reitittimestä internetiin.

Ilman työpöytää salasanavarastoa ei yleensä ole, joten avaimet tallentuvat asetustiedostoon (`~/.config/BMMonitor/`) –
pidä kone omassa käytössäsi. Päivitys: `~/bmm/bin/pip install -U <uusi .whl>` ja `systemctl --user restart bmmonitor`
(tar-paketilla ohjelman oma *Päivitä nyt*).

  **Jos etälaite ei saa yhteyttä:** avaa osoite ensin ohjelman koneella selaimeen; tarkista, että Windowsin
  verkkoprofiili on *Yksityinen* eikä *Julkinen*; kokeile muita listattuja osoitteita (komentokehotteessa `ipconfig`
  näyttää koneen osoitteet); varmista, ettei laite ole vierasverkossa tai reitittimen AP-eristyksen takana.
- **Kieli (suomi / English / Deutsch / Español / Français / Italiano / Svenska / Norsk bokmål / Dansk / Íslenska)** koskee käyttöliittymää, ohjelman omia hälytyksiä ja radioon lähetettäviä vastauksia.
  Ensimmäisellä käynnistyksellä kieli valitaan käyttöjärjestelmän kielen mukaan (muuten englanti). Radiokomennot toimivat
  suomeksi ja englanniksi (`OHJE`/`CMD`, `KUKA`/`WHO`, `NYT`/`NOW`; muilla kielillä käytetään englanninkielisiä); `WX`, `RST` ja `ECHO` ovat samat kaikilla kielillä. Radioon lähtevät
  ruotsin-, norjan- ja tanskankieliset tekstit muunnetaan halutessa ASCII-merkeiksi (å → aa, æ → ae, ø → oe, ä → a, ö → o) ja islannin þ → th, ð → d. Saksan-, espanjan-, ranskan-, italian-,
  ruotsin-, norjan-, tanskan- ja islanninkielinen käännös on konekäännös – korjausehdotukset ovat tervetulleita palautetoiminnolla. Ilmatieteen laitoksen varoitukset ja
  Digitrafficin tiedotteet ovat lähteen kielellä (suomeksi).
- **Palaute / lokit** (Ohjelma-välilehti) lähettää viestin ja zip-paketin ylläpidolle. Salaisuudet (API-avain, passcode,
  check-in-avain) poistetaan ja sijainti pyöristetään lokaattoriksi; paketin voi ladata ja tarkistaa ennen lähetystä.
- **Mittayksiköt (km / mailit)** koskevat kaikkia näytettyjä etäisyyksiä ja nopeuksia sekä hälytyksiä. Asetukset
  tallennetaan aina kilometreinä, joten yksikön vaihto ei muuta säteitä.
- **Päivitykset:** ohjelma tarkistaa GitHubista kerran päivässä, onko uusi versio saatavilla (voi kytkeä pois).
  Windowsissa (asennusohjelmalla asennettu), macOS:ssä ja Linuxissa **Päivitä nyt** lataa uuden version,
  tarkistaa sen julkaisun `SHA256SUMS.txt`-tarkistussummaa vasten, asentaa sen ja käynnistää ohjelman uudelleen –
  ikkuna tai selainvälilehti avautuu uudelleen itse. Testiversiot (beta) tarjotaan, jos *Asenna myös testiversiot (beta)* on valittu,
  muuten vain vakaat versiot. Asennuksettomassa Windows-versiossa ja pip-asennuksessa näytetään latauslinkki tai komento.

| Merkintä | Tarkoittaa |
|---|---|
| `91` | täsmälleen TG 91 |
| `244*` | kaikki 244-alkuiset: 244, 2441, 24420 … |
| `244?` | 244 ja yksi numero perään: 2440–2449 |

## Viestit radioon (DMR ja FM)

Viestit kulkevat APRS-IS-verkon kautta, ja ne toimivat kahdenlaisilla radioilla:

- **DMR-radio:** BrandMeisterin APRS-yhdyskäytävä välittää APRS-viestin DMR-tekstiviestinä radiolle, jonka DMR-ID:hen
  kutsu ja SSID on liitetty SelfCaressa.
- **Analoginen FM-radio, jossa on APRS-viestit:** viestin välittää kuuluvuusalueella oleva iGate. iGaten pitää välittää
  viestejä myös verkosta radioon, ja sen pitää olla kuullut radiosi äskettäin, joten pidä radion oma APRS-majakka päällä.
  Kun ohjelmaan on liitetty oma APRS-radio, viestit voi lähettää myös suoraan sillä (*APRS → Asetukset → Viestit → APRS-viestit radiolla*).

1. **Radion tunnus.** *DMR:* liitä BrandMeister SelfCaressa radiosi DMR-ID:hen APRS-SSID (esim. 7) → radion tunnus on `OH2ABC-7`.
   *FM:* radion APRS-asetuksissa oleva kutsu ja SSID.
   SelfCaren *Text Capture* pitää DMR-viestin tallessa, vaikka radio olisi pois päältä.
2. **Ohjelman APRS-IS-tunnus:** oma kutsu ja SSID, jota mikään muu ohjelma ei käytä (esim. `OH2ABC-13`).
   Jos esim. Graywolf käyttää samaa tunnusta, APRS-IS katkaisee toisen yhteyden.
3. **Passcode:** jätä tyhjäksi, niin se lasketaan kutsusta.
4. **Vastaanottajat:** radion tunnus (esim. `OH2ABC-7`), voi olla useita.
5. Kytke **APRS-IS-lähetys** päälle osion otsikon kytkimestä, **Tallenna** ja **Lähetä testiviesti**.

Viestiloki näyttää tilan: *kuitattu*, *ei kuittausta* (kolme yritystä) tai *hylätty*. Asetus
**Älä odota kuittausta** lähettää viestin kerran ilman viestinumeroa (ei koskaan kahdesti, mutta
perillemenoa ei voi seurata).

### Komennot radiosta

- **DMR-radio:** lähetä yksityisviesti BrandMeisterin APRS-palvelunumeroon (maakoodi + 999, Suomessa **244999**)
  muodossa `<ohjelman APRS-IS-tunnus> <komento>`, esim. `OH2ABC-13 TG244`.
- **FM-radio, jossa on APRS-viestit:** lähetä APRS-viesti suoraan ohjelman APRS-IS-tunnukselle (esim. `OH2ABC-13`) ja
  kirjoita viestiksi pelkkä komento, esim. `TG244`.

| Komento | Vastaus |
|---|---|
| `OHJE` | komentolista |
| `TG244` | kuka puhuu nyt tai puhui viimeksi, milloin ja kauanko |
| `KUKA OH2ABC` (tai pelkkä kutsu) | milloin ja missä asema viimeksi kuultiin |
| `NYT` | käynnissä olevat lähetykset seuratuissa ryhmissä |
| `WX` | sää kotisijainnissa (Open-Meteo), esim. `WX KP20: -2,1C SW 4(9)m/s RH87% 1012hPa lunta` |
| `RST` tai `RST OH2ABC` | signaaliraportti BrandMeisterin tiedoista: viimeisin lähetys, laite, puheryhmä ja aika sekä RSSI (dBm ja S-arvo) ja BER, jos toistin tai hotspot ilmoittaa ne |
| `ECHO teksti` | palauttaa tekstin, yhteyden testaukseen |
| `WL` / `WL HAE` | Winlink (Pat): lukemattomien viestien määrä ja edellinen haku / haku Patin oletusyhteydellä. Vain oma kutsu (kaikki SSID:t), koska haku lähettää radiolla; vastauksessa ei lähettäjiä eikä otsikoita |
| syötteen komento, esim. `SAA` | syötteen uusin otsikko |

`WX`, `RST` ja `ECHO` ovat samat kaikilla kielillä. Jos syötteellä on sama komento, syöte voittaa (asetuksissa näkyy
varoitus). `WX`-vastaus kulkee julkisen APRS-IS:n kautta, joten siinä näkyy vain 4-merkkinen lokaattori, ja sää haetaan
0,1°:een pyöristetylle sijainnille.

Oletuksena komentoja saa lähettää vain oma kutsu ja vastaanottajien kutsut (enintään 10/min).

## Tiedostot

Asetukset, lokit ja tilastot tallentuvat vain omalle koneelle:
- Windows: `%APPDATA%\BMMonitor\`
- macOS: `~/Library/Application Support/BMMonitor/`
- Linux: `~/.config/BMMonitor/`

| Tiedosto | Sisältö |
|---|---|
| `config.json` | asetukset (BrandMeister API-avain ja oma APRS-passcode ovat Windowsissa ja macOS:ssä käyttöjärjestelmän salasanavarastossa, muuten tässä tiedostossa) |
| `calls.csv` | seuratut puhelut (aukeaa Excelissä) |
| `monitor.log` | loki, kun ohjelma toimii ilman komentoikkunaa |
| `config.json.bak` | asetusten edellinen ehjä versio |
| `qso_log.sqlite` | oma loki (Lokit-välilehti) |
| `backups/*.zip` | varmuuskopiot: asetukset ilman avaimia ja yhteysloki |
| `range.sqlite` | kuuluvuus suunnittain (tunti, suunta, etäisyys), viestien määrä tunneittain ja antenninvaihdot |
| `checkin.json`, `checkin/*.csv` | käynnissä oleva check-in-kierros ja päättyneiden kierrosten lokit |
| `tg_names.json`, `feeds_state.json` | välimuistit |

## Kehitys

```
git clone https://github.com/hannulma/monitor-for-amateur-radio
cd monitor-for-amateur-radio
pip install -e ".[test]"
pytest
python -m bmmonitor --demo
```

**Uusi versio:** päivitä `__version__` tiedostoon `bmmonitor/__init__.py` ja pushaa `main`-haaraan. Jos versiota
ei ole vielä julkaistu, GitHub Actions rakentaa Windows-asennusohjelman,
macOS-levykuvan (universal2: Intel ja Apple Silicon), Linux-ohjelman ja Python-paketin, luo tagin `v<versio>` ja julkaisee ne Releases-sivulle.
Tekninen tausta ja rajapinnat: [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Tietosuoja ja allekirjoitus

Ohjelma ei kerää käyttäjistään tietoja ylläpitäjälle (ei käyttötilastoja eikä analytiikkaa).
[Tietosuojaseloste](PRIVACY.md) kertoo, mihin palveluihin ohjelma ottaa yhteyttä, kun kyseinen toiminto on
käytössä, ja miten kunkin saa pois.

**Code signing policy:** Windows-versioita valmistellaan SignPath Foundationin ilmaiseen koodin allekirjoitukseen
(hakemus kesken; siihen asti versiot ovat allekirjoittamattomia). Allekirjoitetuissa versioissa lukee:
*Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
[SignPath Foundation](https://signpath.org/).* Roolit ja käytäntö: [CODE_SIGNING.md](CODE_SIGNING.md).

## Vastuuvapaus

Tämä on itsenäinen harrastusprojekti, **ei BrandMeister-tiimin virallinen tuote**, eikä BrandMeister ole
hyväksynyt tai tue sitä. Käytä verkkoa ja sen rajapintoja [BrandMeisterin sääntöjen](https://wiki.brandmeister.network/index.php/Policies_and_Rules)
ja radioamatööriluvan mukaisesti.

## Lisenssi

[MIT](LICENSE) © 2026 OH2BEA

Asennuspaketeissa on mukana erillisenä ohjelmana [Dire Wolf](https://github.com/wb2osz/direwolf) (© John Langner WB2OSZ,
GPL-2.0) sekä sen käyttämät [Hamlib](https://github.com/Hamlib/Hamlib) (LGPL-2.1) ja macOS:ssä PortAudio (MIT) ja hidapi
(BSD). Niiden lisenssit ja lähdekoodin tarkka versio ovat paketin direwolf-kansiossa (LICENSE-direwolf.txt, SOURCES.txt);
käännösohje on tiedostossa tools/build_direwolf.sh.

SDR-tikkuja varten paketeissa ovat myös erillisinä ohjelmina rtl_test, rtl_fm ja rtl_sdr
([rtl-sdr](https://github.com/osmocom/rtl-sdr), GPL-2.0-or-later, mukana [libusb](https://github.com/libusb/libusb), LGPL-2.1) ja
[dump1090](https://github.com/flightaware/dump1090) (FlightAwaren versio, GPL-2.0-or-later; Windowsissa MSYS2-ajonaikainen
kirjasto, LGPL-3.0) ja [dumpvdl2](https://github.com/szpajder/dumpvdl2) (GPL-3.0-or-later, mukana
[libacars](https://github.com/szpajder/libacars), MIT, ja [zlib](https://github.com/madler/zlib), zlib-lisenssi) ja [acarsdec](https://github.com/f00b4r0/acarsdec) (© Thierry Leconte, Thibaut Varène ja muut, GPL-2.0, mukana [cJSON](https://github.com/DaveGamble/cJSON), MIT). HF-kuuntelun *hfdec* on tämän ohjelman oma apuohjelma (MIT, tools/hfdec), jossa ovat mukana
[ft8_lib](https://github.com/kgoba/ft8_lib) (© Kārlis Goba YL3JG, MIT), KISS FFT (BSD) ja [miniaudio](https://github.com/mackron/miniaudio) (public domain / MIT-0). Laivojen AIS-viestit purkaa [AIS-catcher](https://github.com/jvde-github/AIS-catcher) (© jvde-github ja muut, GPL-3.0), josta verkkopalvelin, tietokannat ja
laiteajurit on jätetty pois. Airspy-vastaanottimien *airspyrx* on niin ikään oma apuohjelma (MIT, tools/airspyrx), joka käyttää
kirjastoa [libairspy](https://github.com/airspy/airspyone_host) (© Airspy, Benjamin Vernoux, Youssef Touil ja muut, BSD). Lisenssit, lähdekoodin tarkat versiot ja pienet muutoksemme ovat paketin sdr-kansiossa (SOURCES.txt);
käännösohje on tiedostossa tools/build_sdr.sh.

APRS-symbolien kuvat ovat Heikki Hannikaisen (OH7LZB) aprs.fi-symbolisarjasta ([hessu/aprs-symbols](https://github.com/hessu/aprs-symbols/)),
jonka tekijä on antanut kaikkien APRS-ohjelmien vapaaseen käyttöön; yksittäisten symbolien lähteet ja lisenssit ovat
tiedostossa bmmonitor/static/aprs-symbols/COPYRIGHT.md. Symbolien englanninkieliset nimet perustuvat luetteloon
[hessu/aprs-symbol-index](https://github.com/hessu/aprs-symbol-index) (CC BY-SA 4.0).

APRS-laitteiden ja -ohjelmien tunnistus perustuu luetteloon [aprsorg/aprs-deviceid](https://github.com/aprsorg/aprs-deviceid)
(Hessu, OH7LZB, ja muut tekijät, CC BY-SA 2.0). Siitä muunnettu tiedosto bmmonitor/static/aprs-devices.json on samalla lisenssillä.

Offline-kartan piirtää [MapLibre GL JS](https://maplibre.org) (BSD-3-Clause) Leaflet-liitännällä
[maplibre-gl-leaflet](https://github.com/maplibre/maplibre-gl-leaflet) (ISC); karttatyylit ovat
[@protomaps/basemaps](https://github.com/protomaps/basemaps)-paketista (BSD-3-Clause), fontit Noto Sans (SIL OFL 1.1) ja
kuvakkeet tangrams/iconsista (MIT). Lisenssit ovat kansiossa bmmonitor/static/vendor/maplibre. Karttadata
© OpenStreetMap contributors (ODbL), pohjakartta [Protomaps](https://protomaps.com).

Lentokoneiden viestit tulkitsee [@airframes/acars-decoder](https://github.com/airframesio/acars-decoder-typescript) (MIT);
lentokenttien nimet ovat [OurAirportsista](https://ourairports.com/data/) (public domain) ja lentoyhtiöiden nimet
[Virtual Radar Serverin luettelosta](https://github.com/vradarserver/standing-data) (CC0). Lisenssit ovat kansiossa
bmmonitor/static/vendor/acars.

DXCC-maiden luettelo (bmmonitor/static/dxcc.json) on muunnettu aineistosta [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json)
(Apache-2.0); lisenssi on tiedostossa bmmonitor/static/dxcc.LICENSE.txt.
