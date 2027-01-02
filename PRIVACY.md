# Tietosuojaseloste / Privacy policy

*Monitor for Amateur Radio (Monitor for BrandMeister)* · ylläpitäjä / maintainer: OH2BEA ·
https://github.com/hannulma/monitor-for-amateur-radio

[English below](#english)

## Suomeksi

**Ohjelma ei kerää käyttäjistään mitään tietoja ylläpitäjälle.** Siinä ei ole käyttötilastoja, analytiikkaa
eikä mainoksia. Kaikki asetukset, lokit ja tallennetut tiedot ovat vain omalla koneellasi
(Windows: `%APPDATA%\BMMonitor`, macOS: `~/Library/Application Support/BMMonitor`, Linux: `~/.config/BMMonitor`).
API-avain ja APRS-passcode tallennetaan käyttöjärjestelmän salasanavarastoon. Ohjelma
ottaa asetuksista ja yhteyslokista varmuuskopion omalle koneellesi kerran vuorokaudessa (Ohjelma → Varmuuskopiot).
Avaimet ja salasanat eivät tallennu kopioihin, ja kopio menee muualle vain, jos valitset itse kansion tai viet tiedoston.

Käyttöliittymä toimii paikallisen palvelimen (`127.0.0.1`) kautta, joka ei näy verkkoon. Jos otat käyttöön
*Selainkäyttö lähiverkossa* -asetuksen (oletus pois), ohjelma kuuntelee lisäksi valitsemassasi portissa koko
lähiverkossa; sinne kirjaudutaan asettamallasi salasanalla (vain sen tiiviste tallennetaan salasanavarastoon) tai
hyväksymällä laite ohjelman omalla koneella (pyynnön IP-osoite ja laitteen nimi näkyvät kysymyksessä ja paikallisessa
lokissa), ja
yhteys on salaamaton HTTP, ellei *Salattu yhteys (HTTPS)* ole päällä – älä avaa porttia internetiin. HTTPS:ää varten
ohjelma luo oman paikallisen varmentajan; sen ja palvelinvarmenteen yksityiset avaimet ovat vain tällä koneella
(config-kansion `tls`), eikä mitään lähetetä ulos. Ohjelma ottaa yhteyttä
alla lueteltuihin palveluihin vain silloin, kun kyseinen toiminto on käytössä. Jokainen palvelu näkee yhteyden
tavallisesti tapaan IP-osoitteesi ja sen, mitä pyydetään; palveluiden omat tietosuojakäytännöt koskevat niitä.

| Palvelu | Milloin | Mitä lähetetään | Miten pois |
|---|---|---|---|
| BrandMeister (api.brandmeister.network) | aina (ohjelman perustoiminto) | yhteys Last Heard -syötteeseen; puheryhmä- ja asemahaut; API-avaimella omien laitteiden hallinta; toistinkartan ollessa näkyvissä kuultujen toistinten ja hotspottien sijainnit (vain laitteen tunnus, välimuisti kuukausi) | sulje ohjelma; API-avaimen voi jättää antamatta |
| BrandMeister Hoseline (hose.brandmeister.network) | kun kuuntelet puheryhmää | valittu puheryhmä | älä käynnistä kuuntelua |
| Laitteen ilmoituspalvelu (Apple web.push.apple.com, Google fcm.googleapis.com, Mozilla, Microsoft) | kun olet ottanut push-ilmoitukset käyttöön laitteella | ilmoituksen otsikko ja teksti päästä päähän salattuna (palvelu ei näe sisältöä), laitteen tilaustunnus | Ohjelma → Ilmoitukset puhelimeen ja tablettiin → Poista käytöstä |
| APRS-IS (esim. rotate.aprs2.net) | kun APRS-viestit / syötteet radioon ovat käytössä | oma kutsu ja passcode, lähtevät APRS-viestit | Syötteet- ja APRS-välilehden kytkimet; jätä APRS-IS-tunnus tyhjäksi |
| GitHub (api.github.com, github.com) | päivitystarkistus kerran päivässä ja päivitys | versiotarkistus, julkaisun lataus | Asetukset → Versio ja päivitykset → automaattinen tarkistus pois |
| Ilmatieteen laitos (opendata.fmi.fi, alerts.fmi.fi), MeteoAlarm, NWS (api.weather.gov, sijainti noin 1 km tarkkuudella), Environment Canada (api.weather.gc.ca, noin 130 km:n alue sijaintisi ympäriltä), NOAA SWPC, STUK (IL:n avoin data), Fintraffic Digitraffic, Trafikverket (Ruotsin tieliikennetiedotteet: valittu keskipiste ja säde), Via Lietuva (restrictions.eismoinfo.lt, Liettuan tieliikennetiedotteet: koko maan lista ilman sijaintiasi), Open-Meteo, CelesTrak, SatNOGS DB | kun kyseinen palvelu on päällä Palvelut-välilehdellä | haut sijaintisi lähialueelta (koordinaatit tai alue) | Palvelut-välilehden kytkimet |
| Safecast (api.safecast.org) | vain kun Säteilyvalvonnan lähteeksi on valittu Safecast, 10 min välein | kotisijaintisi 0,1°:een (noin 10 km) pyöristettynä ja hakusäde | Säteilyvalvonta pois tai lähteeksi STUK |
| Open-Meteo (WX-radiokomento) | vain kun lähetät radiosta komennon `WX`, enintään 10 min välein | kotisijaintisi 0,1°:een pyöristettynä; radioon palaavassa vastauksessa (julkinen APRS-IS) vain 4-merkkinen lokaattori | älä käytä komentoa tai kytke komennot pois |
| Pat (Winlink-ohjelma, oletus localhost:8080) | vain kun Winlink on päällä, 20 s välein | ei mitään ulos koneelta: BM Monitor lukee ja kirjoittaa viestejä Patin kautta; Pat itse ottaa yhteyden Winlinkin palvelimiin tai radioasemiin, kun haet postin (Patin omat asetukset); gateway-valvonnassa Pat hakee Winlinkin julkisen gateway-listan (api.winlink.org) asetetuin välein; sijaintiraportti (vain jos lähetät sen tai valitset automaattisen) lähtee Winlinkiin ja näkyy julkisesti, oletuksena lokaattoriruudun tarkkuudella; radioyhteyksien kirjaus lukee Patin tapahtumalokia (eventlog.json) samalta koneelta, ja lokiin kirjatut yhteydet lähtevät lokipalveluihin vain niiden asetusten mukaan | Winlink pois / gateway-valvonnasta kutsut pois / *Kirjaa radioyhteydet gatewayhin lokiin* pois |
| OpenStreetMap-karttatiilet (tile.openstreetmap.org tai itse valittu) | kun katsot APRS-kuuluvuuskarttaa | katsotut karttatiilet; ohjelman nimi ja versio User-Agentissa | älä avaa karttaa; tiilipalvelimen voi vaihtaa |
| GitHub (github.com, projektin julkaisu *maps*) | vain kun haet offline-karttojen luettelon tai lataat kartan | ei mitään omaa tietoa: ladattavan tiedoston nimi sekä ohjelman nimi ja versio User-Agentissa; ladatun kartan käyttö ei ota yhteyttä minnekään | älä lataa karttoja |
| NTP-aikapalvelin (pool.ntp.org tai time.cloudflare.com); estettynä api.github.com, api.brandmeister.network ja api.open-meteo.com | vain asennuksen tarkistuksessa (Ohjelma → Asennuksen tarkistus), enintään 10 min välein | ei mitään omaa tietoa: tavallinen ajan kysely (NTP) tai pyyntö ilman sisältöä, josta luetaan vastauksen aika | älä avaa asennuksen tarkistusta |
| PSK Reporter (mqtt.pskreporter.info) | vain kun Radiosää on päällä | tilaukset omaan kutsuusi ja 4-merkkiseen lokaattoriruutuusi; asiakastunnuksessa ohjelman nimi, versio ja kutsu | Radiosää pois |
| Reverse Beacon Network (telnet.reversebeacon.net) | vain kun Radiosää ja RBN ovat päällä | kirjautuminen omalla kutsullasi; ohjelma lukee koko CW/RTTY-syötteen ja suodattaa sen itse | Radiosää → Asetukset → RBN pois |
| DX-klusteri (valitsemasi solmu, esim. dxspider.co.uk) | vain kun HF-lista on päällä | kirjautuminen omalla kutsullasi (salaamaton telnet) ja viimeisimpien ilmoitusten pyyntö; oma ilmoitus kuulemastasi asemasta vain, kun painat *Lähetä ilmoitus* – se näkyy julkisesti kutsullasi | HF pois |
| Open-Meteo (tropoarvio) ja NOAA SWPC OVATION (revontuliovaali) | vain kun Radiosää on päällä, enintään 3 h / 10 min välein | ruudukko kotisijaintisi ympäriltä (0,1° tarkkuus) | Radiosää pois |
| POTA (api.pota.app) ja WWFF (spots.wwff.co) | vain kun Aktivoinnit-haku on päällä, minuutin välein (suunnitellut 30 min; suunniteltujen POTA-kohteiden sijainnit puistorajapinnasta, enintään 25 kerrallaan, välimuisti 60 vrk) | ei mitään: ohjelma hakee julkiset listat ja kohteiden tiedot ja suodattaa ne itse | Aktivoinnit pois |
| APRS-IS (autonäkymän APRS-IS-asemat) | kun Asetukset → Autonäkymä → APRS-IS-asemat auton ympäriltä on päällä ja autonäkymä on auki | APRS-IS-suodattimeen auton alue (keskipiste 0,1°:een pyöristettynä, säde 30 km); suodatin näkyy vain APRS-IS-palvelimelle | valinta pois |
| APRS-IS (aktivoijat APRS-kartalle) | kun Aktivoinnit-haku ja APRS-IS-yhteys ovat päällä | APRS-IS-suodattimeen lisätään käynnissä olevien ja 12 h sisällä alkavien aktivointien kutsut (enintään 40), jotta heidän sijaintinsa tulevat kartalle | Aktivoinnit pois |
| PSK Reporter (report.pskreporter.info, UDP) | vain kun Lokit → PSK Reporter on päällä, noin 5 min välein | kirjattujen suorien radioyhteyksien toisen aseman kutsu, taajuus, moodi, lokaattori ja aika sekä oma kutsusi ja 4/6-merkkinen lokaattorisi – julkaistaan PSK Reporterin kartalla | Lokit → PSK Reporter pois |
| POTA (api.pota.app/program/parks) ja WWFF (wwff.co/wwff-data), kohdeluettelot | vain kun painat Aktivoinnit → Oma aktivointi → *Päivitä kohdeluettelot* (enintään kerran vuorokaudessa) | ei mitään omaa tietoa: POTAlle sijaintisi ja kotisi maatunnus (esim. FI); ohjelman nimi ja versio User-Agentissa. Lähimpien kohteiden haku tehdään omalla koneella | älä päivitä luetteloita |
| Oma aktivointi: ilmoitus ja APRS-objekti | vain kun painat Aktivoinnit → Oma aktivointi → *Ilmoita* | POTAan ja WWFF:ään kuten alla (kutsu, kohde, taajuus, moodi, kommentti); APRS-objektina majakan reitillä (radio ja/tai APRS-IS) kohde, taajuus, moodi ja sijaintisi (GPS, muuten kohteen piste) – julkinen | älä paina Ilmoita / poista APRS-objektin valinta |
| POTA, oma ilmoitus (api.pota.app/spot) | vain kun lähetät itse POTA-aktivointisi ilmoituksen lähetystavalla *Suoraan POTAan* | kutsusi, kohde, taajuus, moodi ja kommentti – julkaistaan POTAn julkisessa ilmoituslistassa (ohjelma tarkistaa kohteen ensin POTAsta) | valitse lähetystavaksi APSPOT tai älä lähetä ilmoitusta |
| WWFF Spotline, oma ilmoitus ja kohteiden tarkistus (spots.wwff.co/api) | kun lähetät itse WWFF-aktivointisi ilmoituksen lähetystavalla *Suoraan WWFF:ään*; kohteiden sijainnit suunnitelluille WWFF-aktivoinneille, kun Aktivoinnit-haku on päällä | ilmoituksessa kutsusi, kohde, taajuus, moodi ja kommentti – julkaistaan WWFF:n julkisessa ilmoituslistassa; suunnitellussa aktivoinnissa kutsu, kohde, aika, bandi, moodi ja kommentti julkaistaan WWFF:n agendassa, PIN-koodi vain muokkausta varten (koeilmoitusta ei julkaista); kohdehaussa vain kohteen tunnus. Pyynnöissä ohjelman avain | valitse lähetystavaksi APSPOT tai kytke Aktivoinnit pois |
| APSPOT (APRS-viesti APRS-IS:n tai radion kautta) | vain kun lähetät itse oman aktivoinnin ilmoituksen | kutsusi, kohde, taajuus, moodi ja kommentti – julkaistaan julkisissa aktivointi-ilmoituksissa | älä lähetä ilmoitusta |
| Lentokoneet (ADS-B): adsb.fi (opendata.adsb.fi) tai adsb.lol (api.adsb.lol) | vain kun Lentokoneet (ADS-B) -taso on päällä APRS-kartalla ja lähteeksi on valittu verkkopalvelu tai verkon koneet oman vastaanottimen rinnalle, 15 s välein | kotisijaintisi noin 10 km tarkkuuteen pyöristettynä ja hakusäde (Radarcape ja oma vastaanotin haetaan vain lähiverkosta) | kytke taso pois tai valitse oma vastaanotin |
| Laivat (AIS): Fintraffic Digitraffic (meri.digitraffic.fi) tai aisstream.io | vain kun Laivat (AIS) -taso on päällä APRS-kartalla, noin minuutin välein | kotisijaintisi noin 10 km tarkkuuteen pyöristettynä ja hakusäde; aisstream.io:lle myös oma API-avaimesi. Lisäksi satamakäynnit (15 min välein) ja talvimerenkulun tiedot (10 min välein) Digitrafficista koko Suomen luettelona, ei sijaintiasi | kytke Laivat (AIS) -taso pois |
| Junat, ajokeli ja kelikamerat: Fintraffic Digitraffic (rata.digitraffic.fi, tie.digitraffic.fi) | vain kun Junat- tai Kelikamerat-taso on päällä APRS-kartalla tai valitset ne / ajokelin autonäkymään; junat 10–15 s välein, ajokeli 2 min välein, asemat ja kamerat harvemmin | koko Suomen luettelot (junien sijainnit, tiesääasemat, kamerat), ei sijaintiasi – lähimmät valitaan ohjelmassa; yhden tiesääaseman tiedot haetaan aseman tunnuksella; kelikameroiden kuvat lataa selain suoraan weathercam.digitraffic.fi:stä | kytke tasot ja valinnat pois |
| Ruotsin ajokeli ja kelikamerat: Trafikverket (api.trafikinfo.trafikverket.se) | vain kun Kelikamerat-taso tai autonäkymän ajokeli / kelikamerat on päällä ja kartta tai auto on Ruotsissa tai sen rajalla; ajokeli enintään 5 min välein, kamerat tunnin välein | koko Ruotsin luettelot, ei sijaintiasi – lähimmät valitaan ohjelmassa; pyynnöissä ohjelman avain; kuvat lataa selain suoraan Trafikverketiltä | kytke taso ja valinnat pois |
| Matkavahti ja Liettuan ajokeli: Fintraffic Digitraffic, Trafikverket, Via Lietuva (restrictions.eismoinfo.lt, eismoinfo.lt), säävaroitusten lähde sijainnin maan mukaan | vain kun Matkavahti on päällä ja asema liikkuu (tai autonäkymän ajokeli on päällä Liettuassa); tiedotteet 3–10 min välein, ajokeli ja varoitukset enintään 3–5 min välein | koko maan listat, ei sijaintiasi, suuntaasi eikä määränpäätäsi – ohjelma rajaa ne itse. Suomen yhden tiesääaseman tiedot haetaan aseman tunnuksella. Yhdysvalloissa ja Kanadassa varoituksiin kysytään alue täysiin asteisiin pyöristettynä. Reittipalvelua ei käytetä, eikä ohjelma lähetä sijainnista APRS-majakkaa | kytke Matkavahti pois |
| Säävaroitusten alueet kartalla: valittu varoituslähde (Ilmatieteen laitos, MeteoAlarm, NWS/NOAA api.weather.gov ja mapservices.weather.noaa.gov, Environment Canada) | vain kun Säävaroitukset-taso on päällä APRS-kartalla, 5 min välein | Suomesta ja MeteoAlarmista koko maan varoitukset; NWS:lle ja Environment Canadalle näkyvä kartta-alue täysiin asteisiin pyöristettynä. MeteoAlarm-maissa tarvittaessa aluerajatiedosto gitlab.com:sta (kerran, päivitys tarkistetaan kuukausittain; sama tiedosto haetaan, kun säävaroitushälytykset ovat päällä tällaisessa maassa ilman itse valittuja alueita). Sijaintiasi ei lähetetä: vertailu tehdään ohjelmassa | kytke taso ja palvelu pois |
| Näköyhteys: Open-Meteo (api.open-meteo.com, korkeusmalli) | vain kun painat Näköyhteys-laskennan Laske-painiketta | reitin pisteiden koordinaatit (oma piste A ja piste B) | älä käytä näköyhteyslaskentaa |
| DAPNET (hampager.de) | vain kun lähetät itse hakulaiteviestin (Työkalut → openSPOT → DAPNET) | DAPNET-käyttäjätunnuksesi ja salasanasi (salattu HTTPS-yhteys), vastaanottajan kutsu, lähetinryhmä ja viesti – DAPNET lähettää viestin radiolla julkisesti; salasana on salasanavarastossa | älä lähetä DAPNET-viestejä |
| ACARS/VDL2-dekooderit lähiverkossa (ei internetiin) | kun kytket Valvonta → Lentokoneiden viestit päälle | ohjelma vain vastaanottaa (UDP-portit tai acars_routerin TCP-portit); viestit vain muistissa, niitä ei välitetä eteenpäin; selkokielinen tulkinta tehdään omassa selaimessa | kytke pois |
| Oma openSPOT-hotspotti (lähiverkossa, ei internetiin) | kun olet lisännyt laitteen Työkalut-välilehdelle | kirjautuminen laitteen salasanasta laskettulla tiivisteellä, pikakutsut, profiilin vaihto ja lähettämäsi tekstiviestit, APRS- ja POCSAG-viestit sekä palautettava varmuuskopio (openSPOT3); yhteys on lähiverkon salaamaton HTTP/WebSocket kuten laitteen omassa web-liittymässä; salasana on salasanavarastossa | poista laite Työkaluista |
| RepeaterBook (repeaterbook.com) | vain kun painat Hae (Työkalut → CHIRP); enintään 20 hakua vuorokaudessa | omat RepeaterBook-tunnuksesi (salattu HTTPS) ja hakuehdot (maa, alue, paikkakunta, kutsu tai taajuus) – ei sijaintiasi; tulokset vain muistissa enintään 24 h; tunnus salasanavarastossa | älä käytä hakua tai poista tunnus |
| Toistimet ja majakat: SRAL (automatic.sral.fi) | kun avaat Työkalut-välilehden, kytket APRS-kartan toistintason tai autonäkymän lähimmät toistimet; enintään kerran vuorokaudessa | koko luettelon haku, ei sijaintiasi; DMR-toistimien BrandMeister-tila (BrandMeister Suomen laitelista SRALin kautta) enintään 5 min välein, kun toistinlista tai autonäkymän lähimmät toistimet ovat näkyvissä | älä käytä näitä toimintoja |
| Net-kalenterit: FinDMR-kierros (6kw.fi), W0WC:n BM DMR Nets (Google-kalenteri) ja itse lisäämäsi | kun Netit-osio on päällä (BrandMeister-välilehti), noin 6 tunnin välein | kalenterin haku | Netit-kytkin pois tai poista kalenteri |
| Uutis- ja kalenterisyötteet, jotka itse lisäät | kun syötteet ovat käytössä | syötteen haku | poista syöte |
| Google Apps Script: check-in-taulukko | vain jos yhdistät check-in-taulukon | kirjatut check-in-rivit omaan taulukkoosi | irrota taulukko |
| Google Apps Script: palaute (script.google.com) | **vain kun itse lähetät palautteen** | viestisi ja halutessasi lokit; salaisuudet poistetaan ja sijainti pyöristetään 4-merkkiseksi lokaattoriksi; paketin voi tarkistaa ennen lähetystä | älä lähetä palautetta |
| QRZ Logbook (logbook.qrz.com) | vain jos kytket QRZ-synkronoinnin päälle (Lokit-välilehti); vahvistusten haku ja tuonti, kun API-avain on asetettu | lokiin lisäämäsi yhteydet (kutsu, aika, kaista, raportit, nimi, kommentti) ja oma API-avaimesi; poistettaessa halutessasi poisto QRZ:sta; vahvistusten haussa ja tuonnissa QRZ-lokisi ladataan | Lokit → QRZ Logbook → lähetys pois; Lokit → Vahvistukset → automaattinen haku pois |
| eQSL (www.eqsl.cc) | vain jos kytket eQSL-lähetyksen päälle (Lokit-välilehti); vahvistusten haku, kun salasana on asetettu | lokiin lisäämäsi yhteydet sekä eQSL-käyttäjätunnuksesi ja -salasanasi (HTTPS); vahvistusten haussa tunnus ja salasana (saapuneet kortit ladataan) | Lokit → eQSL → lähetys pois; Lokit → Vahvistukset → automaattinen haku pois |
| LoTW (lotw.arrl.org) | vain jos asetat LoTW-tunnuksen (Lokit → Vahvistukset) | LoTW-käyttäjätunnuksesi ja -salasanasi (HTTPS); ohjelma lataa vain vahvistuksesi, ei lähetä yhteyksiä | poista tunnus tai automaattinen haku |
| HamQTH (www.hamqth.com) | vain jos kytket HamQTH-lähetyksen päälle (Lokit-välilehti) | lokiin lisäämäsi yhteydet, muokkaukset ja halutessasi poistot sekä oma API-avaimesi | Lokit → HamQTH → lähetys pois |
| Wavelog / Cloudlog (asettamasi palvelimen osoite) | vain jos kytket lähetyksen päälle (Lokit-välilehti) | lokiin lisäämäsi yhteydet, API-avaimesi ja asemaprofiilin numero | Lokit → Wavelog / Cloudlog → lähetys pois |
| Club Log (clublog.org) | vain jos kytket Club Log -lähetyksen päälle (Lokit-välilehti) | lokiin lisäämäsi yhteydet, Club Login sähköpostisi, sovellussalasana ja kutsu sekä ohjelman Club Log -API-avain | Lokit → Club Log → lähetys pois |
| HRDLog.net (robot.hrdlog.net) | vain jos kytket HRDLog-lähetyksen päälle (Lokit-välilehti) | lokiin lisäämäsi yhteydet, muokkaukset ja halutessasi poistot, kutsusi ja upload code | Lokit → HRDLog.net → lähetys pois |
| WSJT-X / JTDX (UDP, oletus 127.0.0.1:2237) | kun WSJT-X-liitäntä on päällä | ei mitään ulos: ohjelma vain vastaanottaa WSJT-X:n viestit omalla koneellasi (tai lähiverkossa, jos valitset 0.0.0.0 tai monilähetyksen); kirjatut yhteydet menevät vain valitsemiisi palveluihin | Lokit → WSJT-X / JTDX pois |
| Radiot ja TNC:t (Graywolf / Dire Wolf KISS TCP tai AGWPE, oletus 127.0.0.1; KISS-TNC sarjaportissa) | kun vastaanotto on päällä | ei mitään; vain jos sallit APRS-viestien lähetyksen radiolla, viestit ja kuittaukset lähetetään radiolla (ja Graywolfin iGate voi välittää ne APRS-IS:ään) | APRS → Asetukset → Radiot ja TNC:t pois tai Asetukset → APRS-viestit radiolla pois |
| Autonäkymä (/car): laitteen sijainti | kun autonäkymä on auki ja annat selaimelle sijaintiluvan | sijainti näytetään laitteen kartalla. Jos autonäkymän kartalle on valittu tieliikennetiedotteet, lentokoneet tai laivat, sijainti lähetetään omalle ohjelmallesi, joka hakee niitä sen ympäriltä (lentokone- ja laivapalveluille sijainti pyöristettynä noin 10 km tarkkuuteen kuten kotisijainti); ohjelma ei tallenna sijaintia | älä anna sijaintilupaa tai poista tasot Asetukset → Autonäkymä |
| Täydentävä toisto (APRS → Asetukset → Oma asema) | kun toisto on päällä | radiolla suoraan kuullut radioamatöörien WIDE1-1-paketit lähetetään uudelleen radiolla majakan kutsulla (julkisia, kuten alkuperäinen paketti) | toiston valinta pois |
| iGate (APRS → Asetukset → Oma asema) | kun iGate on päällä | radio → verkko: radiolla kuullut radioamatöörien paketit APRS-IS:ään (julkisia); verkko → radio (valinnainen): APRS-IS:n viestit radiolla kuulluille asemille lähetetään radiolla iGaten tunnuksella (ja viestin perään lähettäjän sijainti enintään kerran 30 min) | iGaten valinnat pois |
| GPS-vastaanotin (APRS → Asetukset → Oma asema) | kun GPS on päällä | ei mitään ulos koneelta: sijainti luetaan omasta GPS:stäsi (sarjaportti, gpsd tai valitsemasi TCP-osoite); se lähtee eteenpäin vain majakassa (GPS-sijainti, SmartBeaconingilla liikkeessä myös suunta, nopeus ja korkeus) tai kotisijaintina palveluille, jos valitset kotisijainnin päivityksen GPS:stä | GPS pois |

Ohjelman lähettämät APRS- ja DMR-viestit ovat radioamatööriliikennettä, joka on luonteeltaan julkista.

Kysymykset: https://github.com/hannulma/monitor-for-amateur-radio/issues

## English

**The program collects no data about its users for the maintainer.** There is no telemetry, analytics or
advertising. All settings, logs and stored data stay on your own computer (paths above). The API key and the APRS
passcode are kept in the operating system's credential store. The program backs up
the settings and the contact log on your own computer once a day (App → Backups). Keys and passwords are not saved in
the copies, and a copy goes elsewhere only if you choose a folder or take the file yourself.

The user interface runs through a local server (`127.0.0.1`) that is not reachable from the network. If you turn on
*Browser access on the local network* (off by default), the program also listens on the port you choose on your
whole local network; remote devices log in with the password you set (only its hash is kept in the credential store) or are
approved on the program's own computer (the request's IP address and device name are shown in the prompt and the local log),
and the connection is unencrypted HTTP unless *Encrypted connection (HTTPS)* is on – do not open the port to the
internet. For HTTPS the program creates its own local certificate authority; its private key and the server key stay on
this computer (the `tls` folder in the config folder), and nothing is sent out. The program
contacts the services listed above only while the corresponding feature is in use. Each service sees your IP address
and what is requested, as with any internet connection; their own privacy policies apply.

- **BrandMeister** – always (core function): Last Heard feed, talkgroup and station lookups; with an API key, managing
  your own devices. While the repeater map is shown: the locations of repeaters and hotspots heard on your talkgroups
  (device ID only; cached for a month).
- **BrandMeister Hoseline** – only while you listen to a talkgroup.
- **Device push service** (Apple, Google, Mozilla, Microsoft) – only after you turn on push notifications on a device:
  the notification title and text, end-to-end encrypted (the service cannot read them), and the device's subscription ID.
- **APRS-IS** – only when APRS messaging or feeds to your radio are enabled (your callsign, passcode, outgoing messages).
  With "APRS-IS stations around the car" in the car view, the car's area (centre rounded to 0.1°, radius 30 km) is put
  in the APRS-IS filter, which only the APRS-IS server sees.
- **GitHub** – daily update check and downloading updates (can be switched off in Settings).
- **Open data services** (FMI, MeteoAlarm, NWS api.weather.gov – location rounded to about 1 km, Environment Canada api.weather.gc.ca – an area of about 130 km around your location, NOAA SWPC, STUK via FMI, Fintraffic Digitraffic, Trafikverket – Swedish road traffic: the chosen centre point and radius, Via Lietuva (restrictions.eismoinfo.lt) – Lithuanian road traffic: the nationwide list without your location, Open-Meteo, CelesTrak,
  SatNOGS DB) – only for services you switch on; requests concern your area.
- **Safecast** (api.safecast.org) – only when Safecast is chosen as the radiation source, every 10 min: your home
  location rounded to 0.1° (about 10 km) and the search radius.
- **Winlink (Pat)** – only when Winlink is on: BM Monitor talks to Pat's local web API (default localhost:8080) and
  sends nothing out itself. Pat connects to the Winlink servers or radio gateways when you fetch mail (Pat's own settings).
  With gateway monitoring on, Pat downloads Winlink's public gateway list (api.winlink.org) at the set interval.
  A position report (only when you send one or turn on the daily report) goes to Winlink and is shown publicly, by
  default rounded to a locator square. Logging radio connections reads Pat's event log (eventlog.json) on this computer;
  logged connections go to log services only according to their settings. The `WL` radio command reply never contains
  senders or subjects. Radio control (Winlink and APRS radios) talks only to rigctld on this computer or
  the address you give.
- **WX radio command** – Open-Meteo, only when you send `WX` from your radio (at most every 10 min): your home location
  rounded to 0.1°; the reply over the public APRS-IS shows only your 4-character locator.
- **OpenStreetMap tiles** – only when you view the APRS coverage map; the tile server can be changed.
- **Offline maps** – GitHub (this project's release *maps*), only when you fetch the map list or download a map: the
  file name and the program's name and version in the User-Agent. Using a downloaded map contacts nothing.
- **Installation check** – checking the computer's clock asks an NTP time server (pool.ntp.org or time.cloudflare.com)
  or, if NTP is blocked, reads the reply time of three servers the app uses anyway; nothing about you is sent.
- **Propagation** – only while the Propagation tab is switched on: PSK Reporter's MQTT feed (subscriptions to your own
  callsign and 4-character locator square; the client ID contains the program name, version and your callsign), the
  Reverse Beacon Network (login with your callsign; the program reads the CW/RTTY feed and filters it itself, can be
  switched off), Open-Meteo (a grid around your home rounded to 0.1°, every 3 h) and NOAA's OVATION aurora oval.
- **DX cluster** – only while the HF list is switched on: the node you chose (for example dxspider.co.uk) gets your callsign as the login
  (unencrypted telnet) and a request for the latest spots. A spot of a station you hear is sent only when you press *Send report*; it is
  public and shown under your callsign.
- **Activation assistant reference lists** – only when you press Activations → My activation → *Update reference
  lists* (at most once a day): POTA's park list for the country codes of your position and home (api.pota.app/program/parks)
  and the WWFF directory (wwff.co/wwff-data). Nothing about you is sent apart from the country code; nearby references
  are looked up on your computer.
- **My activation: announce** – only when you press *Announce*: your spot to POTA and WWFF as below, and an APRS object on
  the beacon's route (radio and/or APRS-IS) with the reference, frequency, mode and your position (GPS, otherwise the
  reference's point) – public.
- **POTA self-spot** – only when you send your own POTA activation spot with *Directly to POTA*: your callsign, the
  reference, frequency, mode and comment are posted to POTA's public spot list (api.pota.app/spot; the reference is checked
  with POTA first).
- **Activations** – only while the Activations lookup is on: the public POTA (api.pota.app) and WWFF (spots.wwff.co)
  spot lists every minute (planned POTA and WWFF activations every 30 min; locations of planned POTA parks from the park API, at most 25 at a time, cached 60 days). Nothing about you is sent; filtering happens locally. When the APRS-IS connection is on, the callsigns of running activations and those starting within 12 h (at most 40) are added to your APRS-IS filter so their positions reach the APRS map.
- **PSK Reporter reports** – only while Logs → PSK Reporter is on, about every 5 minutes: for your logged direct radio
  contacts the other station's callsign, frequency, mode, locator and time, plus your callsign and 4/6-character
  locator, published on the PSK Reporter map.
- **Built-in Direwolf (sound-card radio)** – runs only on your computer and talks to the app over 127.0.0.1; it opens
  the sound card you choose (on macOS this is asked as microphone permission) and makes no network connections.
- **SDR dongle** (only if you choose a use for it) – the bundled decoders run only on your computer and make no network
  connections. Aircraft and their messages are only shown in the app; messages are kept in memory only. HF sound is sent only to browsers that are open to the app and, if you turn it on, to the audio device you choose; nothing is recorded, and decoded FT8/FT4 messages are kept in memory only. The frequency control for WSJT-X answers only on this computer (127.0.0.1). APRS packets are handled like those from a radio: they go to APRS-IS only if
  you have turned the iGate on. The test report is shown in the app and copied only when you press the button.
- **GPS receiver** (only if you turn it on) – the position is read from your own GPS (serial port, gpsd or a TCP
  address you choose) and stays on your computer unless the beacon sends it.
- **Car view: device location** – only if you allow location in the browser while the car view is open: the position
  is shown on that device's map. If road traffic messages, aircraft or ships are selected for the car view's map, the
  position is sent to your own app, which fetches them around it (to the aircraft and ship services rounded to about
  10 km, like the home location); the app does not store it.
- **Fill-in digipeater** (only if you turn it on) – amateur radio packets your radio heard directly with WIDE1-1 are
  transmitted again on your radio with your beacon callsign (public, like the original packet).
- **Position beacon and iGate** (only if you turn them on) – the beacon publishes your home or GPS position (at the precision
  you choose; with SmartBeaconing also course, speed and altitude while moving) with your callsign on the radio and/or APRS-IS, where it is public (e.g. aprs.fi). The iGate forwards
  packets that your radio hears to APRS-IS, where they are public (only amateur radio callsigns). If you also turn on
  *network → radio*, APRS-IS messages addressed to stations your radio has heard are transmitted on your radio with your
  iGate callsign, followed (at most once per 30 minutes) by the sender's latest position. The optional status message publishes the text you set
  (with *my radio's frequency*: the frequency and mode read from your radio) the same way.
- **Own AIS receiver** – ships decoded from your radio by the built-in Direwolf are only shown in the app; nothing is
  forwarded.
- **WWFF Spotline** – when you send your own WWFF activation spot with *Directly to WWFF*: your callsign, the reference,
  frequency, mode and comment are posted to WWFF's public spot list (spots.wwff.co; a test spot is checked but not
  published). A planned activation sends your callsign, the reference, time, band, mode and comment to the public WWFF
  agenda, plus a PIN code that only allows editing it. While the Activations lookup is on, the locations of planned WWFF references are looked up there (only the
  reference is sent). Requests carry the app's API key.
- **APSPOT** – only when you send a spot of your own activation: an APRS message with your callsign, reference,
  frequency, mode and comment, which APSPOT publishes on public spotting sites.
- **Aircraft (ADS-B)** – adsb.fi (opendata.adsb.fi) or adsb.lol (api.adsb.lol), only while the Aircraft (ADS-B) layer is on
  in the APRS map with an online source, or with internet aircraft shown alongside your own receiver, every 15 s: your home location rounded to about 10 km and the search radius.
  A Radarcape or your own receiver is read on the local network only.
- **Line of sight** – Open-Meteo elevation API (api.open-meteo.com), only when you press Calculate in the line-of-sight
  tool: the coordinates of points along the path (your point A and point B).
- **RepeaterBook** (repeaterbook.com) – only when you press Search (Tools → CHIRP), at most 20 searches a day: your own
  RepeaterBook token (encrypted HTTPS) and the search terms (country, region, city, callsign or frequency), not your
  location; results kept in memory for at most 24 h; the token is in the password store.
- **Repeaters and beacons** – SRAL (automatic.sral.fi), when you open the Tools tab, turn on the repeater layer in the
  APRS map or the nearest repeaters in the car view; at most once a day. The whole list is fetched; your location is not sent.
  The BrandMeister status of DMR repeaters (BrandMeister Finland device list via SRAL) at most every 5 minutes while the
  repeater list or the car view's nearest repeaters are shown.
- **DAPNET** (hampager.de) – only when you send a pager message yourself (Tools → openSPOT → DAPNET): your DAPNET
  username and password (encrypted HTTPS), the recipient callsign, transmitter group and the message, which DAPNET
  transmits publicly on the air; the password is in the password store.
- **ACARS/VDL2 decoders on the local network** (not the internet) – while Monitoring → Aircraft messages is on: the app
  only receives (UDP ports or acars_router TCP ports); messages are kept in memory only and not forwarded. They are interpreted
  in your own browser.
- **Your own openSPOT hotspot** (on the local network, not the internet) – once you add the device in the Tools tab:
  login with a hash computed from the device password, quick calls, profile changes and text messages, APRS and POCSAG
  messages you send and a backup you restore (openSPOT3); the
  connection is unencrypted local HTTP/WebSocket like the device's own web interface; the password is in the password store.
- **Ships (AIS)** – Fintraffic Digitraffic (meri.digitraffic.fi) or aisstream.io, only while the Ships (AIS) layer is on
  in the APRS map, about once a minute: your home location rounded to about 10 km and the search radius; for
  aisstream.io also your own API key. In addition port calls (every 15 min) and winter navigation data (every 10 min)
  from Digitraffic as nationwide lists, without your location.
- **Trains, driving conditions and road weather cameras** – Fintraffic Digitraffic (rata.digitraffic.fi, tie.digitraffic.fi),
  only while the Trains or Road weather cameras layer is on in the APRS map or you choose them / driving conditions in the
  car view: nationwide lists (train positions, road weather stations, cameras) without your location – the nearest are picked
  in the app; one station's data is fetched by its ID; the camera images are loaded by the browser directly from weathercam.digitraffic.fi.
- **Swedish driving conditions and road weather cameras** – Trafikverket (api.trafikinfo.trafikverket.se), only while the Road weather
  cameras layer or driving conditions / cameras in the car view are on and the map or car is in Sweden or near its border:
  nationwide lists without your location (the app's own key is sent); images are loaded by the browser directly from Trafikverket.
- **Trip watch and Lithuanian driving conditions** – Fintraffic Digitraffic, Trafikverket, Via Lietuva (restrictions.eismoinfo.lt,
  eismoinfo.lt) and the weather warning source of the country you are in, only while Trip watch is on and your station is moving (or driving
  conditions are on in the car view in Lithuania): nationwide lists without your position, direction or destination – the app filters them
  itself. One Finnish road weather station's data is fetched by its ID. In the United States and Canada warnings are requested for an area
  rounded to whole degrees. No routing service is used, and the app sends no APRS beacon from the position.
- **Weather warning areas on the map** – the chosen warning source, only while the Weather warnings layer is on in the APRS map, every
  5 min: nationwide lists from FMI and MeteoAlarm; for NWS/NOAA (api.weather.gov, mapservices.weather.noaa.gov) and Environment Canada
  the visible map area rounded to whole degrees. For some MeteoAlarm countries the area boundary file is downloaded once from
  gitlab.com (checked for updates monthly); the same file is used by the weather warning alerts in those countries. Your location is
  compared with the areas in the app and not sent.
- **Net calendars** (FinDMR round at 6kw.fi, W0WC's BM DMR Nets on Google Calendar, and any you add) – fetched about
  every 6 hours while the Nets section is switched on.
- **Feeds and calendars you add** – fetched while enabled.
- **Google Apps Script** – only if you connect a check-in sheet (rows go to your own sheet), and **only when you send
  feedback yourself** (your message and, if you choose, logs with secrets removed and location rounded to a
  4-character locator; you can inspect the bundle before sending).
- **QRZ Logbook** (logbook.qrz.com) – only if you switch QRZ sync on (Logs tab): the contacts you add to your log and
  your own API key; optionally deletions. With the key set, confirmations are fetched and, on request, your QRZ log is
  downloaded for import. Automatic confirmation fetching can be turned off (Logs → Confirmations).
- **eQSL** (www.eqsl.cc) – only if you switch eQSL upload on (Logs tab): the contacts you add to your log and your eQSL
  username and password (over HTTPS). With the password set, confirmations are fetched (your incoming cards are downloaded).
- **LoTW** (lotw.arrl.org) – only if you set a LoTW username and password (Logs → Confirmations): only your
  confirmations are downloaded; nothing is uploaded.
- **HamQTH** (www.hamqth.com) – only if you switch HamQTH upload on (Logs tab): the contacts you add, edits and optionally
  deletions, and your own API key.
- **Wavelog / Cloudlog** (the server address you set) – only if you switch it on: the contacts you add, your API key
  and station profile number.
- **Club Log** (clublog.org) – only if you switch it on: the contacts you add, your Club Log email, app password and
  callsign, and the app's Club Log API key.
- **HRDLog.net** (robot.hrdlog.net) – only if you switch it on: the contacts you add, edits and optionally deletions,
  your callsign and upload code.
- **WSJT-X / JTDX** – the app only receives WSJT-X's UDP messages on your computer (or local network if you choose
  0.0.0.0 or multicast) and sends nothing to WSJT-X or elsewhere; logged contacts go only to the services you chose.
- **Radios and TNCs** (Graywolf / Dire Wolf KISS TCP or AGWPE, KISS TNC on a serial port) – receive only, unless you allow APRS messages on the radio (Settings);
  then your messages and acks are transmitted on the radio (and an iGate may pass them to APRS-IS).

APRS and DMR messages sent by the program are amateur radio traffic, which is public by nature.

Questions: https://github.com/hannulma/monitor-for-amateur-radio/issues
