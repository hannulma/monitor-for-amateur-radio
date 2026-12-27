**Vakaa versio 0.55.0.** Tietokoneeseen kytketty SDR-tikku riittää nyt vastaanottimeksi: sillä voi kuunnella laivoja, lentokoneita, APRS-asemia tai HF-bandeja ilman muita ohjelmia. Uusi HF-välilehti näyttää, ketkä kuuluvat nyt. Alla myös 0.51- ja 0.52-sarjojen uudistukset.
*Stable release 0.55.0 – an SDR dongle in your computer is now enough as a receiver: it listens to ships, aircraft, APRS stations or the HF bands without other programs. The new HF tab shows who can be heard now. The 0.51 and 0.52 series features are listed below.*

### Uutta 0.55.0:ssa / New in 0.55.0

**SDR-tikku / SDR dongle**

- **Käyttöönotto:** kytke tikku ja valitse sen käyttö kohdassa *Ohjelma → SDR-tikku*. Linuxissa ja Macissa muuta ei yleensä tarvitse asentaa. Windowsissa RTL-SDR-tikulle vaihdetaan kerran ajuri, ja ohjelma neuvoo sen. Tikulla ei voi lähettää.
  *Getting started: plug in the dongle and choose its use under App → SDR dongle. On Linux and Mac you do not usually need to install anything else. On Windows, an RTL-SDR dongle needs a driver change once, and the app guides you through it. A dongle cannot transmit.*
- **Laivat (AIS):** molemmat AIS-kanavat kuunnellaan yhtä aikaa, ja laivat näkyvät APRS-kartalla ja Valvonta-välilehdellä. Suodatin *Kaikki / Laivat / Tekstiviestit* näyttää myös laivojen ja rannikkoasemien tekstiviestit.
  *Ships (AIS): both AIS channels are received at the same time, and the ships appear on the APRS map and in the Monitoring tab. The filter All / Ships / Text messages also shows text messages from ships and coast stations.*
- **Lentokoneet ja niiden viestit:** ohjelma purkaa koneiden sijainnit (ADS-B, 1090 MHz) ja koneiden ja lentoyhtiöiden tekstiviestit (VDL2, noin 137 MHz). Yksi tikku voi kuunnella molempia vuorotellen. Viestit näkyvät vain tässä ohjelmassa.
  *Aircraft and their messages: the app decodes the positions of aircraft (ADS-B, 1090 MHz) and the text messages between aircraft and airlines (VDL2, around 137 MHz). One dongle can listen to both in turns. The messages are shown only in this app.*
- **APRS ilman radiota:** tikku toimii kuin vain vastaanottava radio. Kartta, iGate, kuuluvuus ja *Kuulunko minä?* käyttävät sen paketteja.
  *APRS without a radio: the dongle works like a receive-only radio. The map, the iGate, coverage and Am I heard? use its packets.*
- **HF-kuuntelu:** kuuntele HF-bandeja selaimessa (USB, LSB, CW, AM) ja näe FT8- ja FT4-viestit ilman muita ohjelmia. WSJT-X, JTDX ja JS8Call voivat käyttää tikkua vastaanottimenaan. Tarvitset HF-antennin ja tikun, jossa on HF-tulo.
  *HF listening: listen to the HF bands in your browser (USB, LSB, CW, AM) and see FT8 and FT4 messages without other programs. WSJT-X, JTDX and JS8Call can use the dongle as their receiver. You need an HF antenna and a dongle with an HF input.*
- **Laitteet:** RTL-SDR-tikut merkistä riippumatta sekä Airspy R2 ja Airspy Mini. Laivojen vastaanotto on kokeiltu oikealla RTL-SDR-tikulla. **Muut käytöt ja Airspy on testattu vain simuloiduilla signaaleilla:** paina *Testaa tikku* ja kerro, miten tikkusi toimii.
  *Devices: RTL-SDR dongles of any brand, the Airspy R2 and the Airspy Mini. Ship reception has been tried with a real RTL-SDR dongle. The other uses and the Airspy have been tested with simulated signals only: press Test the dongle and tell us how yours works.*

**HF-välilehti ja digilähetteet / HF tab and digital modes**

- **Kuka kuuluu nyt:** näet, mitkä asemat HF-bandeilla on juuri kuultu lähialueellasi. Tiedot tulevat DX-klusterista, POTA- ja WWFF-aktivoinneista ja Radiosään lähteistä. Kytke lista päälle HF-välilehdeltä.
  *Who can be heard now: see which stations on the HF bands have just been heard near you. The data comes from the DX cluster, POTA and WWFF activations and the Propagation sources. Turn the list on in the HF tab.*
- **Viritä-painike:** CAT-ohjattu radio siirtyy aseman taajuudelle oikealla moodilla ja kytkee tarvittaessa splitin, jos radio tukee sitä.
  *Tune button: a CAT-controlled radio moves to the station's frequency in the right mode and turns split on when needed, if the radio supports it.*
- **Tarvitsen vielä:** uudet maat, bandit ja lähetelajit merkitään oman lokisi mukaan, ja halutessasi saat niistä hälytyksen.
  *I still need: new countries, bands and types of transmission are marked from your own log, with an alert if you like.*
- **WSJT-X, JS8Call ja FreeDV:** WSJT-X:n ja JS8Callin kuulemat asemat sekä kaikkien kolmen yhteydet tulevat ohjelmaan. CQ-kutsuun voi vastata HF-listasta WSJT-X:n kautta. **Vastaaminen on oletuksena pois,** ja ohjelma kysyy aina vahvistuksen, koska lähetys voi alkaa heti.
  *WSJT-X, JS8Call and FreeDV: stations heard by WSJT-X and JS8Call and contacts from all three come to the app. You can answer a CQ from the HF list through WSJT-X. Answering is off by default, and the app always asks for confirmation, because transmission may start at once.*
- **Radion bandit:** jos ohjelma tarjoaa radiolle bandeja, joita siinä ei ole, valitse oikeat bandit radion asetuksissa.
  *Radio bands: if the app offers bands that your radio does not have, choose the right ones in the radio's settings.*
- **Korjattu:** Windowsissa äänikorttiradio saattoi jäädä ilmoitukseen ”Direwolf ei käynnistynyt”, vaikka Direwolf oli käynnissä.
  *Fixed: on Windows, a sound card radio could stay at the message "Direwolf did not start" although Direwolf was running.*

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

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
