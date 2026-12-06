**Vakaa versio 0.26.0.** Oma POTA-ilmoitus suoraan POTAan, aktivoijat APRS-kartalla, PSK Reporter -raportointi lokista, kartat koko ruudulle, Mitä uutta? -ikkuna, kello, IPv6 sekä macOS-kaatumisen korjaus.
*Stable release 0.26.0 – spot your own POTA activation directly to POTA, activators on the APRS map, PSK Reporter reporting from the log, full-screen maps, a What's new? window, a clock, IPv6, and a fix for the macOS crash.*

### Uutta 0.25.0:n jälkeen / New since 0.25.0

- Aktivoinnit: oman POTA-aktivoinnin voi ilmoittaa suoraan POTAan (kohde tarkistetaan ennen lähetystä); WWFF ja SOTA APSPOTin kautta.
  *Activations: spot your own POTA activation directly to POTA (the reference is checked before sending); WWFF and SOTA through APSPOT.*
- Aktivoinnit: oma säde kilometreinä, etäisyys ja suunta kotoa myös suunnitelluille, välilehden merkki uusista aktivoinneista (★ kaverit).
  *Activations: a radius of your choice in kilometres, distance and bearing from home also for planned activations, a tab badge for new activations (★ friends).*
- APRS-kartan taso Aktivoijat: aktivointia tekevä asema kartalla APRS-sijainnin mukaan, valinnainen hälytys kohteeseen saapumisesta.
  *APRS map layer Activators: a station on an activation is shown by its APRS position, with an optional alert when it arrives at the reference.*
- Loki: yhteydet voi ilmoittaa PSK Reporteriin; 👂 kertoo, kun toinen asema on raportoinut kuulleensa sinut.
  *Log: contacts can be reported to PSK Reporter; 👂 shows when the other station reported hearing you.*
- Kartat koko ruudulle (APRS, Radiosää, toistinkartta, satelliitit) ja karttojen sekä lokin valinnat muistetaan.
  *Full-screen maps (APRS, Propagation, repeater map, satellites), and map and log choices are remembered.*
- APRS-viestien Palvelut-valikkoon APRS Thursday (K HOTG, U HOTG, APRSPH-kirjautuminen) ja EMAIL-2:n GET.
  *APRS message Services menu: APRS Thursday (K HOTG, U HOTG, APRSPH check-in) and EMAIL-2 GET.*
- Yläpalkissa kello (paikallinen aika ja UTC).
  *A clock in the top bar (local time and UTC).*
- Ohjelma → Versio ja päivitykset: Mitä uutta? -ikkuna; päivityksen muutokset näkyvät ennen asennusta.
  *App → Version and updates: a What's new? window; the changes in an update can be read before installing.*
- Lähiverkko: IPv6-osoitteet; Windowsin palomuurisääntö kattaa salatun portin ja päivittyy portin vaihtuessa.
  *Local network: IPv6 addresses; the Windows firewall rule covers the encrypted port and is updated when the port changes.*
- APRS-radiot: TNC-2-tekstitila vanhemmille Kenwoodeille (kokeellinen, vain vastaanotto).
  *APRS radios: TNC-2 text mode for older Kenwoods (experimental, receive only).*

### Korjattu / Fixed

- macOS: ohjelma ei enää kaadu suljettaessa eikä päivitettäessä.
  *macOS: the program no longer crashes when it is closed or updated.*
- Toistinkartta säilyttää näkymänsä välilehtiä vaihdettaessa ja ikkunan kokoa muutettaessa.
  *The repeater map keeps its view when switching tabs and resizing the window.*
- Laivat (AIS) näkyvät kartalla heti haun jälkeen.
  *Ships (AIS) appear on the map right after they are fetched.*
- Ohjelma-välilehden uutta-merkki on nyt sininen piste.
  *The new-features marker on the App tab is now a blue dot.*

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
