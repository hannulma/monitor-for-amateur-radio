**Vakaa versio 0.19.0.** Tämän version uutuus on toistinkartta BrandMeister-välilehdellä.
*Stable release 0.19.0 – a repeater map on the BrandMeister tab.*

### Uutta 0.18.0:n jälkeen / New since 0.18.0

- **Toistinkartta:** BrandMeister-välilehden QSO-osion otsikosta voi valita *QSO-loki* tai *Toistinkartta*. Kartalla näkyy seurattujen puheryhmien liikenne viimeisen 30 minuutin ajalta sen toistimen tai hotspotin kohdalla, jonka kautta puhuja lähetti; käynnissä oleva lähetys sykkii kutsun kanssa ja vanhemmat himmenevät. Hotspottien sijainti on karkeistettu noin 5–10 km:n tarkkuuteen. Kartan alue tulee automaattisesti seurattujen puheryhmien maatunnuksista (esim. 244 → Suomi, 91 → maailma), tai sen voi valita (maailma, Eurooppa, maa, oma tallennettu näkymä). Laajoissa näkymissä maat väritetään puhujien maan mukaan. Laitteiden sijainnit haetaan BrandMeisterista vain kartan ollessa näkyvissä. Yhteysehdokkaiden tunnistus jatkuu kartan aikana, ja uusi ehdokas näkyy otsikossa.
- **Radiosää** avautuu koko maailman näkymään.
- Korjaus: kartat eivät enää nouse kuuntelupaneelin päälle.

*Repeater map: the QSO section on the BrandMeister tab can show a QSO log or a repeater map. The map shows traffic on your monitored talkgroups during the last 30 minutes at the repeater or hotspot each speaker used; live transmissions pulse with the callsign and older ones fade. Hotspot locations are rounded to about 5–10 km. The map area follows the country codes of your talkgroups (e.g. 244 → Finland, 91 → world) or can be chosen (world, Europe, a country, a saved view). Wide views colour countries by the speakers' country. Device locations are fetched from BrandMeister only while the map is shown. Contact candidates are still detected while the map is shown, and a new one appears in the header. The Propagation map opens to a world view. Fix: maps no longer cover the listening panel.*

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
