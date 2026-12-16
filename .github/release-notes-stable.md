**Vakaa versio 0.35.0.** Aktivointiavustaja, diplomiseuranta, kilpailuapu, GPS-vastaanotin ja WSJT-X-liitäntä.
*Stable release 0.35.0 – activation assistant, award tracking, contest help, GPS receiver and WSJT-X link.*

### Uutta 0.33.0:n jälkeen / New since 0.33.0

- Aktivointiavustaja (Aktivoinnit → Oma aktivointi): lähin POTA-puisto ja WWFF-kohde GPS-sijainnista, omat kohteet lokiin (MY_POTA_REF, MY_WWFF_REF, MY_SOTA_REF), laskuri tarvittavista yhteyksistä ja yhdellä painalluksella oma ilmoitus POTAan ja WWFF:ään sekä APRS-objekti.
  *Activation assistant (Activations → My activation): the nearest POTA park and WWFF reference from your GPS position, your own references in the log (MY_POTA_REF, MY_WWFF_REF, MY_SOTA_REF), a counter of the contacts needed, and one press to spot to POTA and WWFF and send an APRS object.*
- Diplomiseuranta (Lokit → Diplomit): DXCC-maat kaistoittain ja tiloittain, lokaattoriruudut kartalla VUCC-etenemisen kanssa sekä kaista × CW/puhe/data -ruudukko; vahvistukset LoTW:stä, eQSL:stä ja QRZ:sta.
  *Award tracking (Logs → Awards): DXCC entities per band and mode, grid squares on a map with VUCC progress, and a band × CW/phone/data grid; confirmations from LoTW, eQSL and QRZ.*
- Kilpailuapu (Lokit → Kilpailu): kilpailutila, tuplavaroitus jo kutsua kirjoitettaessa, sarjanumerot ja Cabrillo 3.0 -vienti esim. SRAL:n kilpailuihin ja Field Dayhin.
  *Contest help (Logs → Contest): contest mode, a dupe warning while you type the call, serial numbers and Cabrillo 3.0 export for e.g. SRAL contests and Field Day.*
- GPS-vastaanotin oman sijainnin lähteeksi (mikä tahansa NMEA-GPS, gpsd tai TCP), SmartBeaconing majakalle sekä APRS-kartalla etäisyys ja suunta, mittatyökalu ja oma suuntanuoli.
  *A GPS receiver as the source of your position (any NMEA GPS, gpsd or TCP), SmartBeaconing for the beacon, and on the APRS map distance and bearing, a measuring tool and your own heading arrow.*
- WSJT-X / JTDX / MSHV -liitäntä: FT8- ja FT4-yhteydet suoraan lokiin ja dekoodatut asemat Radiosään kartalle, myös ilman verkkoa.
  *WSJT-X / JTDX / MSHV link: FT8 and FT4 contacts straight into the log and decoded stations on the Propagation map, also offline.*
- Uudet lokipalvelut: Wavelog / Cloudlog, Club Log ja HRDLog.net.
  *New log services: Wavelog / Cloudlog, Club Log and HRDLog.net.*
- APRS-tiedotteet ja ANSRVR-ryhmäviestit (APRS → Tiedotteet ja ryhmät): kuullut tiedotteet yhdellä taululla, omat tiedotteet toistoineen sekä ryhmiin liittyminen ja ryhmäviestit.
  *APRS bulletins and ANSRVR group messages (APRS → Bulletins and groups): heard bulletins on one board, your own bulletins with repeats, and joining groups and group messages.*
- Kenttäkäyttö ilman verkkoa: offline-kartta myös Radiosäähän, toistuvat yhteysvirheet lokiin harvemmin ja uudet vianetsintäaiheet (kartta ilman verkkoa, GPS, WSJT-X).
  *Field use without a network: the offline map for Propagation too, repeating connection errors logged less often, and new troubleshooting topics (map offline, GPS, WSJT-X).*

### Korjattu / Fixed

- ADIF-tietueissa muut kuin DMR-yhteydet saivat virheellisesti alatilan DMR (esim. MODE SSB, SUBMODE DMR), myös lokipalveluihin lähetetyissä.
  *ADIF records for non-DMR contacts wrongly got the submode DMR (e.g. MODE SSB, SUBMODE DMR), also those sent to log services.*
- Satelliittien nopeuden näyttö ei enää kaadu.
  *The satellite speed display no longer fails.*

### Tietolähteet / Data

Map data © OpenStreetMap contributors (ODbL), basemap [Protomaps](https://protomaps.com). DXCC entity list from [k0swe/dxcc-json](https://github.com/k0swe/dxcc-json) (Apache-2.0).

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
