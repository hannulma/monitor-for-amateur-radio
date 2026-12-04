**Vakaa versio 0.21.0.** Uutta: Winlink-sähköposti Pat-ohjelman kautta omalla välilehdellään, Winlink-gatewayn valvonta ja APRS-IS-lähetyksen pääkytkin uudessa paikassa.
*Stable release 0.21.0 – Winlink email through Pat on its own tab, Winlink gateway monitoring and the APRS-IS sending switch in a new place.*

### Uutta 0.20.0:n jälkeen / New since 0.20.0

- **Winlink-välilehti** (APRS · Syötteet · Winlink): Winlink-sähköposti ilmaisen Pat-ohjelman kautta (getpat.io). Saapuneet, lähtevät, lähetetyt ja arkisto, viestin luku liitteineen, uusi viesti ja vastaus, arkistointi ja poisto. *Hae posti nyt* lähettää lähtevät ja hakee saapuneet; viereisestä valikosta voi valita minkä tahansa Patin yhteysaliaksen (internet, packet, ARDOP, VARA). Halutessa automaattinen haku 30 min – 12 h välein; jos yhteys kulkee radiolla, ohjelma varoittaa lähetyksestä ilman valvontaa.
- **Hälytys uudesta Winlink-viestistä:** työpöytäilmoitus, välilehden merkki lukemattomista ja halutessa tekstiviesti radioon.
- **Oma Winlink-osoite** (KUTSU@winlink.org) näkyy kopiointipainikkeen kanssa, ja vihje kertoo, milloin internetistä tuleva posti menee perille.
- **Patin tila ja käynnistys:** onko Pat asennettu (jos ei, ohje ja linkki) ja käynnissä, *Käynnistä Pat* -painike ja automaattinen käynnistys ohjelman mukana (Linuxissa systemd-palvelu pat-http, jos sellainen on). Välilehti on piilossa koneilla, joilla Patia ei ole.
- **Gateway-valvonta** omalle Winlink-gatewaylle (RMS): Winlinkin gateway-lista haetaan Patin kautta, ja ohjelma näyttää, milloin gateway on viimeksi raportoinut, sekä sen kanavat. Hälytys, kun gateway ei ole raportoinut asetettuun aikaan tai putoaa listalta, ja ilmoitus, kun se toimii taas.
- **APRS-IS-lähetyksen pääkytkin** on nyt kohdassa *APRS → Asetukset → APRS-IS-yhteys ja vastaanottajat*. Syötteet-välilehdellä ja viestien tilarivillä on linkki kytkimeen, ja ohjelma varoittaa, jos tunnus ja vastaanottajat on asetettu mutta lähetys on pois päältä.
- Linuxilla vahvistettu toimivaksi (Ubuntu, NeoAPRS ja Pat).

*Winlink tab (APRS · Feeds · Winlink): Winlink email through the free Pat client (getpat.io) – inbox, outbox, sent and archive, reading with attachments, new message and reply, archive and delete. Fetch mail now sends outgoing and fetches incoming mail; the menu beside it picks any of Pat's connect aliases (internet, packet, ARDOP, VARA). Optional automatic fetching every 30 min – 12 h, with a warning when the connection goes over radio (unattended transmission). New Winlink mail raises a desktop notification, a tab badge and optionally a text message to your radio. Your Winlink address (CALL@winlink.org) is shown with a copy button and a hint on when internet mail gets through. Pat status: installed (with instructions and link if not) and running, a Start Pat button and optional start with the app (systemd service pat-http on Linux if present); the tab is hidden where Pat isn't installed. Gateway monitoring for your own Winlink gateway (RMS): Winlink's gateway list is fetched through Pat, showing when the gateway last reported and its channels, with an alert when it stops reporting or drops off the list and a notice when it is back. The APRS-IS sending master switch is now in APRS → Settings → APRS-IS connection and recipients, linked from the Feeds tab and the message status, with a warning when login and recipients are set but sending is off. Confirmed working on Linux (Ubuntu with NeoAPRS and Pat).*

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
