**Vakaa versio 0.33.0.** Offline-kartta APRS-kartalle koko maailmasta ja aktivoinnit APRS-kartalla kohteen kohdalla.
*Stable release 0.33.0 – an offline map of the whole world for the APRS map, and activations shown at the reference on the APRS map.*

### Uutta 0.32.0:n jälkeen / New since 0.32.0

- Offline-kartta APRS-kartalle (APRS → Asetukset → Kartta ja tasot → Offline-kartta): lataa vektorikartta maittain (tarkkuus katujen ja kylien tasolle) ja valitse APRS-kartan pohjaksi Ladattu kartta. Kartta toimii ilman verkkoyhteyttä myös lähiverkon puhelimilla ja tableteilla, vaalealla ja tummalla teemalla. Tarjolla kaikki maailman maat maanosittain ryhmiteltyinä ja hakukenttä; suurimmat maat ovat osina, ja Näytä-painike rajaa kartan alueen. Koko maailman karkea kartta tulee aina mukaan. Lataus jatkuu katkoksen jälkeen ja tarkistetaan SHA-256-summalla.
  *Offline map for the APRS map (APRS → Settings → Map and layers → Offline map): download a vector map per country (detail down to streets and villages) and choose Downloaded map as the APRS map base. Works without a network connection, also on phones and tablets on the local network, in light and dark themes. All countries of the world, grouped by continent, with a search box; the largest countries come in parts, and the Show button outlines a map's area. A coarse world map is always included. Downloads resume after an interruption and are verified with SHA-256.*
- Kartat päivittyvät palvelimella automaattisesti neljännesvuosittain; päivitys tulee käyttöön vasta kokonaan valmiina, ja ohjelma näyttää päivitettävät kartat listassa.
  *Maps are updated on the server automatically every quarter; an update goes live only when complete, and the app shows maps with an update in the list.*
- APRS-kartan Aktivoijat-taso näyttää myös aktivoinnit, joiden aktivoijan APRS-sijaintia ei ole kuultu: käynnissä olevat ja suunnitellut aktivoinnit merkitään kohteen kohdalle (suunniteltu katkoviivalla).
  *The APRS map's Activators layer also shows activations whose activator has no APRS position heard: running and planned activations are marked at the reference (planned with a dashed outline).*

### Kartta-aineisto / Map data

Map data © OpenStreetMap contributors (ODbL), basemap [Protomaps](https://protomaps.com). Kartat ladataan projektin GitHub-julkaisusta *maps*.
*Maps are downloaded from the project's GitHub release* maps.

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
