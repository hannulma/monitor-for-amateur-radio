**Vakaa versio 0.22.1.** Tietoturvakorjaus: Winlink-välilehden *Avaa Pat* -linkki kootaan nyt tarkistetuista osista (vain oman koneen http- tai https-osoite ja portti numerona), eikä asetusten tekstiä käytetä sellaisenaan (GitHubin CodeQL-tarkastuksen havainto). Muuten sama kuin 0.22.0:
*Stable release 0.22.1 – security fix: the Winlink tab's Open Pat link is now built from checked parts (only this computer's http/https address and a numeric port) instead of the settings text as is (found by GitHub's CodeQL scan). Otherwise the same as 0.22.0:*

**0.22.0:** Winlinkin radioyhteydet ja sijaintiraportti, APRS-palveluvalikko, radion ohjaus ja taajuus yläpalkissa sekä Etsi radioni.
*Stable release 0.22.0 – Winlink radio connections and position report, an APRS services menu, radio control with the frequency in the top bar, and Find my radio.*

### Uutta 0.21.0:n jälkeen / New since 0.21.0

- **Winlinkin radioyhteydet** (Winlink → Asetukset → Radioyhteydet): packet (Direwolf tai soundmodem, Kenwoodin TNC), ARDOP, VARA HF, VARA FM ja PACTOR. Jokaiselle yhteydelle kohde (gateway tai toinen asema, packetissa myös digipiitterin kautta) ja halutessa taajuus; *Valitse gateway…* näyttää lähimmät gatewayt Winlinkin listalta. BM Monitor kirjoittaa asetukset Patiin ja luo yhteysaliakset, jotka näkyvät Hae posti nyt -valikossa; omiin Patin aliaksiisi se ei koske. Modeemille ja radion ohjaukselle *Testaa*-painikkeet.
- **Sijaintiraportti Winlinkiin:** *Lähetä sijainti* tai automaattisesti kerran vuorokaudessa; tarkkuus lokaattoriruutu (oletus 6 merkkiä) tai tarkka, kommentti. Winlink näyttää raportit julkisesti kartallaan.
- **Radion ohjaus (Hamlib)** Winlinkille ja APRS-radioille: oma rigctld tai BM Monitor käynnistää rigctld:n valitulle radiomallille (yli 280 mallia) ja CAT-portille. *Testaa* kertoo taajuuden ja moodin.
- **Taajuus yläpalkissa:** ohjatun APRS-radion taajuus näkyy yläpalkissa, ja klikkaamalla voi valita APRS-taajuuden tai kirjoittaa oman. Radio on totuus: käsin käännetty taajuus näkyy, eikä ohjelma palauta vanhaa. Taajuutta ei vaihdeta heti ohjelman oman lähetyksen jälkeen. Jos radion ohjaus ei salli vaihtoa (esim. pelkkä lähettimen avaus -silta), taajuus vain näytetään ja syy kerrotaan.
- **APRS-palveluvalikko** viestilomakkeessa: APRS Thursday, ANSRVR-ryhmäviesti, APRS OTA (ketkä ovat äänessä, jahtaa, aktivoi) ja sähköposti EMAIL-2:n kautta; valinta täyttää vastaanottajan ja komennon alun ja kertoo, mitä lisätään. Mukana myös ohje BM Monitorin omaan bottiin radiosta.
- **APRS-radiot:** tyypit ryhmitelty sen mukaan, mitä sinulla on, ja jokaisen alla lyhyt ohje; selkokieliset sarjaporttivirheet. **Etsi radioni** käy sarjaportit läpi pelkästään kuuntelemalla (ei lähetä mitään) ja kertoo, mistä portista ja millä nopeudella tulee paketteja.
- Winlinkin *+ Uusi viesti* on nyt Viestit-osion otsikossa.

*Winlink radio connections (Winlink → Settings → Radio connections): packet (Direwolf or soundmodem, a Kenwood TNC), ARDOP, VARA HF, VARA FM and PACTOR, each with a target (gateway or station, packet also via a digipeater) and an optional frequency; Choose gateway… lists the nearest gateways from Winlink's list. BM Monitor writes the settings to Pat and creates connect aliases shown in the Fetch mail menu, leaving your own Pat aliases alone; Test buttons for the modem and radio control. Position report to Winlink: Send position or once a day, rounded to a locator square (6 characters by default) or exact, with a comment; Winlink shows reports publicly on its map. Radio control (Hamlib) for Winlink and APRS radios: your own rigctld, or BM Monitor starts rigctld for the chosen model (over 280) and CAT port; Test shows the frequency and mode. Frequency in the top bar: a controlled APRS radio's frequency is shown in the top bar; click to pick an APRS frequency or type one. The radio is the truth: turning the dial by hand shows and is never undone; the frequency is not changed right after the app's own transmission, and if the radio control does not allow changes (e.g. a bridge that only keys the transmitter) the frequency is just shown with the reason. APRS services menu in the message form: APRS Thursday, ANSRVR group message, APRS OTA (who is on, chase, activate) and email through EMAIL-2; picking one fills in the recipient and the start of the command and says what to add, plus a pointer to BM Monitor's own bot from the radio. APRS radios: types grouped by what you have, each with a short hint; plain-language serial port errors. Find my radio goes through the serial ports by listening only (sends nothing) and tells which port and speed gives packets. Winlink's + New message is now in the Messages header.*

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
