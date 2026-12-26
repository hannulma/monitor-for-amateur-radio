**Vakaa versio 0.52.0.** APRS on tämän version aihe: asemakortti ja asemien seuranta, hätäviestien hälytys, omat objektit kartalle ja viesti, joka lähtee, kun asema kuuluu. Alla myös 0.50- ja 0.51-sarjojen uudistukset.
*Stable release 0.52.0 – this release is about APRS: the station card and followed stations, alerts for emergency messages, your own objects on the map and messages that are sent when a station is heard. The 0.50 and 0.51 series features are listed below.*

### Uutta 0.52.0:ssa / New in 0.52.0

- **Asemakortti:** klikkaa asemaa APRS-kartalla ja valitse *Asemakortti*. Näet aseman reitin, nopeuden, laitteen tai ohjelman, mitä kautta radiosi on sen kuullut, viimeisimmät paketit ja viestinne.
  *Station card: click a station on the APRS map and choose Station card. You see its track, speed, radio or program, how your radio heard it, its latest packets and your messages.*
- **Seuraa asemia:** saat ilmoituksen, kun asema alkaa taas kuulua, lähtee liikkeelle, saapuu valitsemallesi alueelle, poistuu sieltä tai hiljenee.
  *Follow stations: you are notified when a station is heard again, starts moving, arrives in an area you chose, leaves it or goes quiet.*
- **APRS-hätäviestit:** ohjelma hälyttää, kun asema lähettää sijaintinsa hätätilassa. Hälytys tulee oletuksena myös hiljaisina tunteina. Ohjelma ei ilmoita viranomaisille. Asetus: APRS → Asetukset → Hälytykset.
  *APRS emergency messages: the app alerts you when a station sends its position in the emergency state, by default also during quiet hours. The app does not notify the authorities. Setting: APRS → Settings → Alerts.*
- **Omat objektit kartalle:** merkitse muille APRS-käyttäjille paikka, esimerkiksi tapahtuma tai este. Paina karttaa pitkään tai napsauta hiiren oikealla painikkeella. Objekti poistuu muiden kartoilta, kun poistat sen tai sen aika päättyy.
  *Your own objects on the map: mark a place, such as an event or an obstacle, for other APRS users. Press and hold the map or right-click it. The object disappears from other maps when you delete it or its time runs out.*
- **Viesti, joka lähtee, kun asema kuuluu:** valitse viestilomakkeessa *Milloin → Kun asema kuuluu*. Ohjelma yrittää uudelleen, jos asema ei kuittaa, ja kertoo, kun viesti on perillä.
  *A message that is sent when the station is heard: choose When → When heard in the message form. The app tries again if the station does not acknowledge the message and tells you when it has been delivered.*
- **Kuuntelutaajuus:** asemakortti näyttää taajuuden, jolla asema kertoo kuuntelevansa, ja CAT-ohjatun radion voi virittää sille yhdellä painikkeella. Oma majakka voi kertoa samoin sinun taajuutesi (oletuksena pois).
  *Listening frequency: the station card shows the frequency a station says it is listening on, and a CAT-controlled radio can be tuned to it with one button. Your own beacon can tell your frequency too (off by default).*
- **APRS-kyselyt:** ohjelma vastaa, kun toinen asema kysyy esimerkiksi, mitä asemia kuulet suoraan (`?APRSD`), ja voit kysyä samaa muilta. **Vastaaminen on oletuksena päällä;** voit kytkeä sen pois kohdasta APRS → Asetukset → Viestit.
  *APRS queries: the app answers when another station asks, for example, which stations you hear direct (`?APRSD`), and you can ask others the same. Answering is on by default; you can turn it off in APRS → Settings → Messages.*
- **LoRa-APRS** (kokeellinen): lisää LoRa-laite, jossa on KISS-portti, ja valitse radion käytöksi LoRa-APRS. Kokeilematta oikealla laitteella: kerro, miten se toimii.
  *LoRa APRS (experimental): add a LoRa device with a KISS port and set the radio's use to LoRa APRS. Not yet tested with a real device: please tell us how it works.*
- **Kartat** ulottuvat osion alareunaan, ja selitteet ovat kartan alla.
  *Maps reach the bottom of their section, with the legend below the map.*
- **Korjattu:** etäisyys ja suunta näkyvät taas kaikilla kartan korteilla (puuttuivat versiosta 0.51.1), ja tehonsäätö on poistettu niiltä radioilta, joiden tehoa ei voi lukea muuttamatta sitä.
  *Fixed: distance and direction are shown again on all map cards (missing in 0.51.1), and the power control has been removed for radios whose power cannot be read without changing it.*

### Korjattu 0.51.1:ssä / Fixed in 0.51.1

- **Tärkeä: tarkista radiosi lähetysteho,** jos ohjaat radiota Kenwood-tyyppisellä CAT-ohjauksella (mm. Kenwood, Elecraft, FlexRadio, QRPLabs). Versioissa 0.51.0b1–0.51.0 radiopaneelin avaaminen saattoi jättää radion pienimmälle teholle. Nyt paneeli ei muuta tehoa.
  *Important: check your radio's transmit power if you control it with Kenwood-type CAT control (Kenwood, Elecraft, FlexRadio, QRPLabs and others). In versions 0.51.0b1–0.51.0, opening the radio panel could leave the radio at its lowest power. The panel no longer changes the power.*
- **Radiot-ikkuna avautuu heti,** vaikka radio vastaisi hitaasti, eikä jää enää tilaan ”Ladataan…”. Jos tietoja ei saada, ikkuna kertoo syyn. Painikkeet, joita radio ei todellisuudessa tue, jäävät pois.
  *The Radios window opens at once even if a radio answers slowly, and no longer gets stuck at "Loading…". If the data cannot be read, the window tells the reason. Keys that the radio does not actually support are left out.*
- **APRS-kartta ei enää jumita,** kun zoomaat lähelle tai kun kartta päivittyy minuutin välein. Kartta piirtää vain näkyvän alueen asemat ja muuttaa vain sitä, mikä on muuttunut. Kun siirrät karttaa nopeasti, reunoille tulevat asemat ilmestyvät siirron päätyttyä.
  *The APRS map no longer freezes when you zoom in or when it refreshes once a minute. It draws only the stations in the visible area and changes only what has changed. When you move the map quickly, stations at the edges appear when the movement ends.*
- **Avoin kortti pysyy auki** ja sen tiedot päivittyvät, vaikka kartta päivittyy.
  *An open card stays open and its details are updated when the map refreshes.*
- **Autonäkymän kartta** näyttää viimeisen tunnin asemat eikä koko vuorokautta, ja se kuormittaa puhelinta ja tablettia vähemmän.
  *The car view map shows the stations of the last hour instead of the whole day, and it loads your phone or tablet less.*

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

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
