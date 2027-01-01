**Vakaa versio 0.57.0.** Lentokoneiden viestit näkyvät nyt selkokielellä, ja SDR-tikun kuuntelussa on vesiputous ja FM-kuuntelu 2 metrillä ja 70 senttimetrillä. Alla myös 0.55- ja 0.52-sarjojen uudistukset.
*Stable release 0.57.0 – aircraft messages are now shown in plain language, and listening with the SDR dongle has a waterfall and FM on 2 m and 70 cm. The 0.55 and 0.52 series features are listed below.*

### Uutta 0.57.0:ssa / New in 0.57.0

**Kuuntelu SDR-tikulla / Listening with the SDR dongle**

- **Vesiputous:** näet signaalit taajuuden ympäriltä, enintään 1 MHz kerralla. Napsauta signaalia, niin tikku kuuntelee sitä. Taajuus ja lähetelaji vaihtuvat heti samalla kaistalla.
  *Waterfall: see the signals around the frequency, up to 1 MHz at a time. Click a signal and the dongle listens to it. Frequency and mode change at once within the same band.*
- **FM-kuuntelu 2 metrillä ja 70 senttimetrillä:** kohinasalpa, kanava-askeleet ja pikavalinnat maan mukaan (kutsukanavat, APRS, ISS). Tarvitset näille alueille sopivan antennin.
  *FM listening on 2 m and 70 cm: squelch, channel steps and quick choices for your country (calling channels, APRS, ISS). You need an antenna made for these bands.*
- **Korjattu:** lentokoneet, niiden viestit ja laivat eivät käynnistyneet RTL-SDR-tikulla, jos syöttöjännite antenniin (bias-T) oli päällä.
  *Fixed: aircraft, their messages and ships did not start on an RTL-SDR dongle when the bias-T was on.*

**Lentokoneiden viestit / Aircraft messages**

- **Selkokielellä:** ohjelma kertoo, mistä viestissä on kyse, esimerkiksi *Laskeutuminen · Casablanca → Helsinki*, ja *Näytä tiedot* avaa sen taulukkona. Mukana ovat mm. lähtö- ja saapumisajat, sää, koneen varoitukset ja moottorien arvot. Kaikkia viestejä ei voi tulkita, ja alkuperäinen viesti näkyy aina. Viestit pysyvät omassa ohjelmassasi.
  *In plain language: the app tells what a message is about, for example Landing · Casablanca → Helsinki, and Show details opens it as a table. This covers departure and arrival times, weather, aircraft warnings, engine values and more. Not every message can be interpreted, and the original message is always shown. The messages stay in your own app.*
- **Lennonjohdon ja ohjaajien viestit (CPDLC)** näkyvät samassa luettelossa, ja yleisimmät lauseet ovat omalla kielelläsi.
  *Messages between air traffic control and pilots (CPDLC) are in the same list, with the most common phrases in your own language.*
- **Koneet kartalle viesteistä:** kone, joka kertoo viestissä paikkansa, näkyy violettina kartalla ja lentokonelistalla, vaikka ADS-B ei kuuluisi.
  *Aircraft on the map from messages: an aircraft that reports its position in a message is shown in violet on the map and in the aircraft list, even when no ADS-B is heard.*
- **Perinteinen ACARS ja kanavien valinta:** tikku kuuntelee VDL2:n lisäksi myös ACARSia noin 131 MHz:n alueella. Kanavat tulevat kotisijainnin mukaan, ja ne voi valita itse.
  *Classic ACARS and channel choice: in addition to VDL2, the dongle listens to ACARS around 131 MHz. The channels follow your home position, and you can choose them yourself.*
- **Yksi viesti, yksi rivi:** osissa saapuva viesti täydentyy samalla rivillä, ja pitkä viesti näkyy lyhennettynä.
  *One message, one row: a message that arrives in parts fills up on the same row, and a long message is shortened.*

**Laivat, lentokoneet ja APRS-kartta / Ships, aircraft and the APRS map**

- **Turvalaitteet ja muut AIS-viestit:** loistot ja poijut ovat omassa näkymässään ja kartalla, ja viallinen näkyy punaisena. *Muut*-näkymä kertoo selkokielellä esimerkiksi säätiedot ja sataman liikennevalot.
  *Aids to navigation and other AIS messages: lights and buoys have their own view and appear on the map, with faulty ones in red. The Other view tells in plain language about weather data and port traffic signals, for example.*
- **Vain omalla vastaanottimella kuullut:** kartalla voi näyttää vain itse kuullut laivat ja lentokoneet, tai täydentää niitä verkon tiedoilla.
  *Only what your own receiver has heard: the map can show only the ships and aircraft you heard yourself, or complete them with data from the network.*
- **Korjattu:** APRS-kartalta puuttuivat asemat, joiden kutsussa on yli kuusi merkkiä, esimerkiksi DMR-toistimet. Myös verkosta tulevat objektit näkyvät nyt tasolla *APRS-IS-asemat*.
  *Fixed: stations whose callsign has more than six characters, such as DMR repeaters, were missing from the APRS map. Objects from the network are now shown on the APRS-IS stations layer too.*
- **Korjattu:** pelastushelikopterit ja AIS-hätälähettimet näkyvät aina laivalistalla ja kartalla.
  *Fixed: rescue helicopters and AIS distress transmitters are always shown in the ship list and on the map.*

Laivojen ja VDL2-viestien vastaanotto on kokeiltu oikealla RTL-SDR-tikulla. **Perinteinen ACARS ja Airspy on testattu vain simuloiduilla signaaleilla:** paina *Testaa tikku* ja kerro, miten tikkusi toimii.
*Reception of ships and VDL2 messages has been tried with a real RTL-SDR dongle. Classic ACARS and the Airspy have been tested with simulated signals only: press Test the dongle and tell us how yours works.*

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
- **Laitteet:** RTL-SDR-tikut merkistä riippumatta sekä Airspy R2 ja Airspy Mini.
  *Devices: RTL-SDR dongles of any brand, the Airspy R2 and the Airspy Mini.*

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

### Tärkeää, jos päivität versiosta 0.51.0 / Important when updating from 0.51.0

- **Tärkeä: tarkista radiosi lähetysteho,** jos ohjaat radiota Kenwood-tyyppisellä CAT-ohjauksella (mm. Kenwood, Elecraft, FlexRadio, QRPLabs). Versioissa 0.51.0b1–0.51.0 radiopaneelin avaaminen saattoi jättää radion pienimmälle teholle. Nyt paneeli ei muuta tehoa.
  *Important: check your radio's transmit power if you control it with Kenwood-type CAT control (Kenwood, Elecraft, FlexRadio, QRPLabs and others). In versions 0.51.0b1–0.51.0, opening the radio panel could leave the radio at its lowest power. The panel no longer changes the power.*

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
