**Vakaa versio 0.25.0.** Aktivoinnit (POTA ja WWFF) omalla välilehdellään hälytyksineen, karttatasoineen ja lokin kohdetunnuksineen, oman aktivoinnin ilmoitus APSPOTin kautta, JOTA-JOTI sekä korjauksia karttoihin, APRS-viesteihin ja Linuxiin.
*Stable release 0.25.0 – activations (POTA and WWFF) on their own tab with alerts, a map layer and log references, spotting your own activation through APSPOT, JOTA-JOTI, and fixes to maps, APRS messages and Linux.*

### Uutta 0.24.1:n jälkeen / New since 0.24.1

- **Aktivoinnit-välilehti:** äänessä olevat POTA- ja WWFF-aktivoinnit (aika, kutsu, kohde, taajuus, moodi, etäisyys) ja suunnitellut aktivoinnit kahdeksi vuorokaudeksi. Suodattimet: alue (kotimaa, enintään 500 km, enintään 1500 km tai koko maailma – kotimaa kotisijainnista, joten toimii missä maassa tahansa), ohjelmat, bandit ja moodit. Kaverit näkyvät aina.
- **Hälytykset:** kaveri aloittaa aktivoinnin, uusi aktivointi suodattimillasi tai suunniteltu aktivointi vuorokautta ennen – työpöydälle, puhelimeen ja halutessa radioon.
- **Radiosään kartalla** uusi taso *Aktivoinnit (POTA, WWFF)*.
- **Loki:** rivin napsautus avaa kirjauksen kutsu, bandi, taajuus, moodi ja kohde valmiina; kohde täyttyy myös kutsua kirjoitettaessa. Uudet kentät aktivointikohde (POTA/WWFF/SOTA) ja tapahtuma; ADIF-vienti ja -tuonti POTA_REF, WWFF_REF, SOTA_REF ja CONTEST_ID.
- **Ilmoita oma aktivointi:** lomake lähettää APRS-viestin APSPOT-palvelulle, joka julkaisee ilmoituksen POTA-, WWFF- ja SOTA-ilmoituksiin. Koeilmoitus ei julkaise mitään. APRS-viestien Palvelut-valikossa APSPOT-komennot.
- **JOTA-JOTI:** partiolaisten radioviikonlopun päivät, muistutus viikkoa ennen ja alkaessa sekä viikonlopun yhteyksien merkintä lokiin (CONTEST_ID=JOTA).
- **APRS-viestit:** valinta *Näytä kaikki kuultu liikenne* (muille osoitetut viestit, tiedotteet ja kuittaukset himmennettyinä). Viestiloki siirretty Syötteet-välilehdeltä APRS-välilehdelle kartan alle.
- **Kartat:** tasovalinta pienennettävissä (APRS-kartta, Radiosää); toistinkartan valinta ja näkymä palautuvat oikein käynnistyksessä ja välilehteä vaihdettaessa.
- **Linux:** ohjelma lisää sovellusvalikkoon käynnistimen *Monitor for Amateur Radio* kuvakkeineen (myös telakkaan kiinnitettävä).
- **Tietoturva:** GitHubin CodeQL-havainto korjattu (lokin tunniste osoitteessa vain numerona); botti ei vastaa APRS-palveluille.
- SOTA ei ole mukana: SOTAn rajapinnan käyttöehdot vaativat ennakkohyväksynnän.

*Activations tab: POTA and WWFF activations on the air (time, callsign, reference, frequency, mode, distance) and planned activations for the next two days. Filters: area (home country, within 500 km, within 1500 km or the whole world – the home country comes from your home location, so it works in any country), programs, bands and modes; friends are always shown. Alerts: a friend starts an activation, a new activation matching your filters, or a planned activation a day ahead – desktop, phone and optionally your radio. New Propagation map layer Activations (POTA, WWFF). Log: clicking a row opens a log entry with callsign, band, frequency, mode and reference filled in; the reference is also filled in while typing a callsign; new fields activation reference (POTA/WWFF/SOTA) and event; ADIF export and import of POTA_REF, WWFF_REF, SOTA_REF and CONTEST_ID. Spot your own activation: a form sends an APRS message to the APSPOT service, which posts it to POTA, WWFF and SOTA spots; a test spot publishes nothing; APSPOT commands in the APRS Services menu. JOTA-JOTI: the Scouts' radio weekend dates, reminders a week ahead and at the start, and tagging that weekend's contacts in the log (CONTEST_ID=JOTA). APRS messages: "Show all heard traffic" (messages to others, bulletins and acks, dimmed); the message log moved from the Feeds tab to the APRS tab below the map. Maps: collapsible layer control (APRS map, Propagation); the repeater map's choice and view restore correctly at start-up and when switching tabs. Linux: the program adds a Monitor for Amateur Radio launcher with its icon to the application menu (can be pinned to the dock). Security: a CodeQL finding fixed (the log ID in a URL is numeric only); the bot never replies to APRS services. SOTA is not included: the SOTA API terms require prior approval.*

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
