**Vakaa versio 0.51.0.** Yläpalkin Radiot-valikko näyttää kaikki radiosi, ja CAT-ohjattavalle radiolle avautuu radiopaneeli. Laitteet-välilehden osiot ovat nyt BrandMeister- ja Winlink-välilehdillä. Alla myös 0.48–0.50-sarjojen uudistukset.
*Stable release 0.51.0 – the Radios menu in the top bar shows all your radios, and a CAT-controlled radio opens a radio panel. The sections of the Devices tab are now on the BrandMeister and Winlink tabs. The 0.48–0.50 series features are listed below.*

### Uutta 0.51.0:ssa / New in 0.51.0

- **Radiot-valikko ja radiopaneeli** (yläpalkki): näet kaikkien radioidesi tilan yhdellä silmäyksellä. Jos radiota voi ohjata tietokoneelta (CAT, Hamlib), sen näytöstä avautuu paneeli: HF-radiolle viisarimittari, säätönuppi ja bandit, FM-radiolle etupaneeli ja puhelimella käsiradio. Painikkeet tulevat siitä, mitä radiosi osaa, ja muistipaikat ovat ohjelman omia. Paneeli ei avaa lähetintä. Uutta, kokeiltu simuloiduilla radioilla: kerro, miten se toimii omalla radiollasi.
  *Radios menu and radio panel (top bar): see the status of all your radios at a glance. If a radio can be controlled from the computer (CAT, Hamlib), its display opens a panel: an S-meter, tuning knob and bands for an HF radio, a front panel for an FM radio and a handheld on a phone. The keys come from what your radio can do, and the memory channels are the app's own. The panel never keys the transmitter. This is new and tested with simulated radios: please tell us how it works with yours.*
- **Majakka odottaa, kun radio ei ole APRS-taajuudella:** myös digi, iGaten lähetys ja viestit odottavat, kun radion ohjaus kertoo radion olevan muualla. Ohjelma kertoo syyn, ja yksi painike palauttaa radion APRS-taajuudelle. Jokaisella radiolla on oma muokattava lista APRS-taajuuksista; valmiina ovat maasi 2 metrin taajuus ja HF-APRS.
  *The beacon waits when the radio is not on an APRS frequency: the digipeater, iGate transmissions and messages also wait when radio control says the radio is elsewhere. The app tells you why, and one button takes the radio back. Each radio has its own editable list of APRS frequencies, with your country's 2 m frequency and HF APRS ready.*
- **Laitteet-välilehti poistui:** seurattavat toistimet, hotspotit ja kaverit ovat BrandMeister-välilehden alaosassa ja gateway-valvonta Winlink-välilehdellä. Osioiden otsikot kertovat tilanteen, ja Winlink-välilehteen tulee merkki, jos gateway lakkaa raportoimasta. Laitteesi, kaverisi ja hälytyksesi säilyvät.
  *The Devices tab is gone: watched repeaters, hotspots and friends are at the bottom of the BrandMeister tab and gateway monitoring is on the Winlink tab. The section headings show the situation, and the Winlink tab gets a mark if the gateway stops reporting. Your devices, friends and alerts are kept.*
- **APRS-kartan suodatin koskee kaikkia APRS-tasoja:** *Suoraan kuullut* näyttää vain sen, minkä oma radiosi on kuullut suoraan, myös sääasemista ja objekteista. Verkosta saadut asemat näkyvät himmeinä, ja sama asema näkyy vain kerran.
  *The APRS map filter applies to every APRS layer: Heard directly shows only what your own radio has heard directly, including weather stations and objects. Stations from the network are dimmed, and a station is shown only once.*
- **Digirig Mobile:** CAT-ohjaus ja lähettimen avaus toimivat samasta sarjaportista. Myös ohje on korjattu: Digirig Mobile avaa lähettimen RTS-linjalla, Digirig Lite äänikortin GPIO:lla. Kokeilematta oikealla laitteella.
  *Digirig Mobile: CAT control and PTT work through the same serial port. The guide has been corrected too: Digirig Mobile keys the transmitter with the RTS line, Digirig Lite with the sound card GPIO. Not yet tested with the real device.*
- **Vain radion ohjaus (CAT):** uusi radiotyyppi esimerkiksi HF-radiolle, jota ei käytetä APRS:ään.
  *Radio control only (CAT): a new radio type, for example for an HF radio not used for APRS.*
- **Asennuksen tarkistus** kattaa kaikkien radioiden ohjauksen, ja linkki vie suoraan sen radion asetuksiin.
  *The installation check covers control of every radio, with a link straight to that radio's settings.*

### Uutta 0.50.0:ssa / New in 0.50.0

- **Kuulunko minä?** (Ohjelma → Kuulunko minä?): yhdestä näkymästä näet, kuka on kuullut omat lähetyksesi. APRS: mitkä digit toistivat pakettisi ja mikä iGate vei ne verkkoon, etäisyyksineen. DMR: viimeisimmät lähetyksesi BrandMeisterissä ja signaalin laatu, jos toistin tai hotspot ilmoittaa sen. HF ja digimoodit: PSK Reporterin ja RBN:n raportit bandeittain. Näkymä ei lähetä mitään.
  *Am I heard? (App → Am I heard?): one view shows who has heard your own transmissions. APRS: which digipeaters repeated your packets and which iGate took them to the network, with distances. DMR: your latest transmissions on BrandMeister and the signal quality if the repeater or hotspot reports it. HF and digital modes: PSK Reporter and RBN reports by band. The view transmits nothing.*
- **Lähetys usealla radiolla:** valitse radiolle käyttö VHF, UHF, HF tai satelliitti. Kun kaistoja on useita, valitset kaistoittain majakan, viestit, lähetyspolun ja sen, millä kaistoilla digi toistaa kuullut paketit, esimerkiksi VHF:ltä UHF:lle. Yhden radion asema toimii kuten ennen.
  *Transmitting with several radios: set the use of each radio to VHF, UHF, HF or satellite. With several bands you choose per band the beacon, messages, transmit path and on which bands the digipeater repeats heard packets, for example from VHF to UHF. A station with one radio works as before.*
- **Satelliittiradio** (145,825 MHz): kuullut paketit menevät kartalle ja verkkoon. Majakka, viestit ja satelliitista kuultujen pakettien toisto maanpäälliselle kaistalle ovat oletuksena pois. Uutta: kerro, miten se toimii.
  *Satellite radio (145.825 MHz): heard packets go to the map and the network. The beacon, messages and repeating packets heard from a satellite on a terrestrial band are off by default. This is new: please tell us how it works.*
- **APRS-kartta radioittain ja radioiden vertailu:** kun radioita on vähintään kaksi, näet, mitä kukin radio kuuli, mitkä asemat kuuli vain se ja kuinka kaukaa suoraan. Näin voi verrata esimerkiksi antenneja.
  *APRS map by radio and radio comparison: with two or more radios you can see what each radio heard, which stations only it heard and how far away it heard directly. Handy for comparing antennas, for example.*
- **Oma iGate odottaa** oman majakkasi kanssa 8 sekuntia ja vie sen verkkoon vain, jos kukaan muu ei vienyt. Näin näet, mitkä muut iGatet kuulevat sinut.
  *Your own iGate waits 8 seconds with your own beacon and takes it to the network only if nobody else did. This way you see which other iGates hear you.*
- **Korjattu:** kahden radion kuulema sama paketti lasketaan vain kerran, ja digi peruu oman toistonsa myös silloin, kun toisen digin toisto kuullaan radiolla, joka antaa paketit tekstinä (Yaesu FTM, TNC-2).
  *Fixed: the same packet heard by two radios is counted only once, and the digipeater cancels its own repeat also when another digipeater's copy is heard with a radio that delivers packets as text (Yaesu FTM, TNC-2).*

### Uutta 0.49.0:ssa / New in 0.49.0

- **Matkavahti** (Palvelut → Matkavahti): kun asemasi liikkuu, ohjelma kertoo edessä olevat tieliikennetiedotteet (Suomi, Ruotsi ja Liettua), liukkaan tien ja säävaroitukset. Tiedot näkyvät autonäkymässä, tulevat puheena ja halutessasi viestinä radioon. Sijainti tulee autonäkymän laitteelta, ohjelman GPS:ltä tai oman radiosi APRS-paketeista. Reittiä ei lasketa, eikä sijaintiasi lähetetä reittipalveluun. Oletuksena pois.
  *Trip watch (Services → Trip watch): when your station is moving, the app tells you about road traffic notices (Finland, Sweden and Lithuania), slippery roads and weather warnings ahead. They are shown in the car view, spoken and, if you like, sent as a message to your radio. The position comes from the car view device, the app's GPS or your own radio's APRS packets. No route is calculated and your position is not sent to a routing service. Off by default.*
- **Signaalin reitti** (Ohjelma → Signaalin reitti): elävä kaavio radioista ohjelman kautta verkkoihin ja palveluihin. Liikkuva piste on paketti, ja katkennut yhteys näkyy punaisena syyn kanssa. Osaa klikkaamalla pääset sen asetuksiin.
  *Signal path (App → Signal path): a live diagram from your radios through the app to the networks and services. A moving dot is a packet, and a broken connection is shown in red with the reason. Click a part to open its settings.*
- **Liettuan tieliikennetiedotteet** (Via Lietuva): tietyöt, vaurioituneet tiet ja sillat sekä nopeus-, leveys- ja painorajoitukset listassa, kartalla ja hälytyksinä. Ajokeli autonäkymässä myös Liettuassa.
  *Lithuanian road traffic notices (Via Lietuva): roadworks, damaged roads and bridges, and speed, width and weight limits in the list, on the map and as alerts. Driving conditions in the car view also in Lithuania.*
- **Asennuksen tarkistus** kertoo, jos tieliikennetiedotteiden maa ei vastaa kotisijaintiasi, ja antaa sarjaportissa olevalle radiolle siihen sopivan ohjeen.
  *The installation check tells you if the road traffic notice country does not match your home location, and gives a fitting fix for a radio on a serial port.*
- **Korjattu:** Ruotsin tieliikennetiedotteiden lähteenä näkyi kartalla Fintraffic, nyt Trafikverket.
  *Fixed: on the map, Swedish road traffic notices showed Fintraffic as their source. It now says Trafikverket.*

### Uutta 0.48.0:ssa / New in 0.48.0

- **Säävaroitukset APRS-kartalla:** uusi taso *Säävaroitukset* näyttää voimassa olevien varoitusten alueet keltaisella, oranssilla ja punaisella (katkoviiva = alkaa myöhemmin). Aluetta klikkaamalla näkyvät kaikki paikkaa koskevat varoitukset. Suomi, MeteoAlarm-maat, Yhdysvallat ja Kanada.
  *Weather warnings on the APRS map: the new Weather warnings layer shows the areas of warnings in force in yellow, orange and red (dashed line = starts later). Click an area to see every warning for that place. Finland, the MeteoAlarm countries, the United States and Canada.*
- **MeteoAlarm kotisijainnin mukaan kaikissa maissa,** esimerkiksi Saksassa, Espanjassa ja Italiassa. Alueen voi halutessaan valita itse. Osassa maista ohjelma lataa aluerajat kerran (noin 31 Mt). **Korjaus:** Ranskassa, Islannissa ja Alankomaissa osa varoituksista jäi aiemmin huomaamatta pois.
  *MeteoAlarm by home location in every country, for example Germany, Spain and Italy. You can still choose a region yourself. For some countries the app downloads the area boundaries once (about 31 MB). Fix: in France, Iceland and the Netherlands some warnings were silently missed before.*
- **Hiljaiset tunnit** (Ohjelma → Hiljaiset tunnit): valitsemanasi aikana hälytyksistä ei tule ilmoituksia, ääntä eikä radioviestejä, ja lopuksi tulee yksi yhteenveto. Punaiset säävaroitukset tulevat aina läpi. Oletuksena pois.
  *Quiet hours (App → Quiet hours): during the period you choose, alerts cause no notifications, sounds or radio messages, and one summary arrives at the end. Red weather warnings always come through. Off by default.*
- **Ruotsin kelikamerat ja ajokeli** (Trafikverket): kamerat APRS-kartalla ja autonäkymässä, ajokeli lähimmältä tiesääasemalta autonäkymässä. Sijaintiasi ei lähetetä.
  *Swedish road cameras and driving conditions (Trafikverket): cameras on the APRS map and in the car view, driving conditions from the nearest road weather station in the car view. Your location is not sent.*
- **Ohjattu käyttöönotto** ehdottaa säävaroitusten, tieliikennetiedotteiden, revontulien ja säteilyn lähteet kotisijaintisi mukaan. Itse valittua lähdettä se ei muuta.
  *The setup wizard suggests the sources for weather warnings, road traffic, aurora and radiation by your home location. It never changes a source you chose yourself.*
- **Säävaroitusten kieli:** ajat (nyt, ma, ti…) näkyvät ohjelman kielellä, ja Ilmatieteen laitoksen varoitukset tulevat ruotsiksi tai englanniksi, kun ohjelman kieli ei ole suomi.
  *Weather warning language: times (now, Mon, Tue…) are shown in the app language, and Finnish Meteorological Institute warnings come in Swedish or English when the app language is not Finnish.*
- **Ohjeet:** viestit radioon ja komennot toimivat DMR-radioiden lisäksi FM-radioilla, joissa on APRS-viestit.
  *Help texts: messages to the radio and commands work with FM radios that have APRS messaging as well as with DMR radios.*

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
