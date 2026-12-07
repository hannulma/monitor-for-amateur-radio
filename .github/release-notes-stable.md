**Vakaa versio 0.27.0.** Lentokoneet (ADS-B) APRS-kartalle hätäkoodihälytyksineen sekä oma WWFF-ilmoitus suoraan WWFF:ään.
*Stable release 0.27.0 – aircraft (ADS-B) on the APRS map with emergency-squawk alerts, and spotting your own WWFF activation directly to WWFF.*

### Uutta 0.26.0:n jälkeen / New since 0.26.0

- APRS-kartalle taso Lentokoneet (ADS-B): lähteeksi adsb.fi, adsb.lol, Radarcape tai oma vastaanotin, säde 25–450 km; konekortti, koneen seuranta, korkeussuodatin ja kuvakkeet konetyypin mukaan (koko säädettävissä), merkissä korkeus lentopintana.
  *APRS map layer Aircraft (ADS-B): source adsb.fi, adsb.lol, Radarcape or your own receiver, radius 25–450 km; aircraft card, follow an aircraft, altitude filter and icons by aircraft type (adjustable size), with the altitude shown as a flight level.*
- Valinnainen hälytys hätäkoodeista 7700 ja 7500 sekä erikseen 7600; hätäkoodin koneet korostetaan punaisella.
  *Optional alert on emergency squawks 7700 and 7500, and separately 7600; aircraft with an emergency code are highlighted in red.*
- Aktivoinnit: oman WWFF-aktivoinnin voi ilmoittaa suoraan WWFF:ään (kohde tarkistetaan, koeilmoitus tarkistetaan julkaisematta).
  *Activations: spot your own WWFF activation directly to WWFF (the reference is checked; a test spot is checked without publishing it).*
- Aktivoinnit: suunniteltujen WWFF-aktivointien kohteille sijainti, joten etäisyys, suunta, oma säde ja APRS-kartan Aktivoijat toimivat myös niille.
  *Activations: planned WWFF activations get the reference location, so distance, bearing, your own radius and the Activators map layer work for them too.*

### Korjattu / Fixed

- Lentokoneet: haku ei enää epäonnistu virheeseen "Unterminated string", ja lentoasemien maa-ajoneuvot ja esteet eivät näy lentokoneina.
  *Aircraft: fetching no longer fails with "Unterminated string", and airport ground vehicles and obstacles are not shown as aircraft.*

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
