**Vakaa versio 0.20.0.** Uutta: lokin vahvistukset ja ADIF-tuonti, italian kieli, Safecast-säteilyvalvonta, käynnistysruutu sekä radiokomennot WX, RST ja ECHO.
*Stable release 0.20.0 – log confirmations and ADIF import, Italian, Safecast radiation monitoring, a splash screen and the radio commands WX, RST and ECHO.*

### Uutta 0.19.0:n jälkeen / New since 0.19.0

- **Loki, vaihe 2:** ADIF-tuonti muista lokiohjelmista (esikatselu: uudet, jo lokissa olevat ja virheelliset). Vahvistukset (QSL) haetaan QRZ Logbookista, eQSL:stä ja LoTW:stä, käsin tai automaattisesti 12 tunnin välein. Lokissa on QSL-sarake ja vahvistussuodatin, ja ADIF-vienti sisältää vahvistukset. Puuttuvat yhteydet voi tuoda QRZ-lokista.
- **Italiano:** käyttöliittymä, radiokomentojen vastaukset ja check-in-ohje italiaksi.
- **Säteilyvalvonnan lähteeksi Safecast:** vapaaehtoisten mittariverkko koko maailmassa (CC0). Mukana vain tuoreet kiinteiden mittarien lukemat, ja hälytys perustuu säteen sisällä olevien asemien mediaaniin. STUK on edelleen vaihtoehtona Suomessa.
- **Radiokomennot WX, RST ja ECHO** (samat kaikilla kielillä): sää kotisijainnissa, signaaliraportti BrandMeisterin tiedoista (RSSI/BER, jos toistin tai hotspot ilmoittaa ne) ja tekstin palautus yhteyden testaukseen. Jos syötteellä on sama komento, syöte voittaa, ja asetuksissa näkyy varoitus.
- **Käynnistysruutu** ohjelman ikkunassa, selaimessa ja lähiverkon laitteilla; virhetilanteessa selkeä ilmoitus ja *Lataa uudelleen*.
- **"Tekstiviesti radioon" -valintojen alla** näkyy, kenelle viesti lähtee, tai varoitus, jos vastaanottaja tai APRS-IS-tunnus puuttuu, sekä suora linkki asetukseen.

*Log phase 2: ADIF import from other logging programs (preview of new, already logged and invalid records). Confirmations (QSL) are fetched from QRZ Logbook, eQSL and LoTW, manually or automatically every 12 hours; the log has a QSL column and filter, and ADIF export includes confirmations. Missing contacts can be imported from the QRZ log. Italian: UI, radio command replies and the check-in guide. Safecast as a radiation source: a worldwide volunteer network (CC0); only fresh readings from fixed meters are used and the alert is based on the median of the stations within the radius; STUK remains an option in Finland. Radio commands WX, RST and ECHO (the same in every language): weather at your home location, a signal report from BrandMeister data (RSSI/BER when the repeater or hotspot reports them) and an echo for testing the link; a feed with the same command wins, with a warning in the settings. A splash screen in the app window, browser and LAN devices, with a clear error and Reload when something fails. "Text message to radio" options now show who the message goes to, or a warning if the recipient or APRS-IS login is missing, with a direct link to the setting.*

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
