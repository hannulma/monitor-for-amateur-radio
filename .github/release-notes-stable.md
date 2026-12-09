**Vakaa versio 0.29.0.** Itsenäinen APRS-asema: äänikorttiradio ohjelman omalla Direwolfilla, majakka, iGate ja tilaviesti, APRS-symbolit kuvakkeina, uudistetut APRS-asetukset sekä uusi Valvonta-välilehti laivoille (myös oma AIS-vastaanotin) ja lentokoneille.
*Stable release 0.29.0 – a standalone APRS station: sound-card radio with the built-in Direwolf, beacon, iGate and status message, APRS symbols as icons, reorganised APRS settings, and a new Monitoring tab for ships (including your own AIS receiver) and aircraft.*

### Uutta 0.27.0:n jälkeen / New since 0.27.0

- Itsenäinen APRS-asema: äänikorttiradio ohjelman omalla Direwolfilla (esim. FTM-100 + HRI-200), lähettimen avaus radion ohjauksella, sarjaportilla, CM108:lla tai VOXilla; äänitasot ja Testaa lähetys.
  *Standalone APRS station: sound-card radio with the app's own Direwolf (e.g. FTM-100 + HRI-200), PTT by radio control, serial port, CM108 or VOX; audio levels and Test transmit.*
- Oma asema: sijaintimajakka, iGate (radio → APRS-IS) ja tilaviesti, johon voi lisätä radion taajuuden ja moodin.
  *Own station: position beacon, iGate (radio → APRS-IS) and a status message that can include the radio's frequency and mode.*
- APRS-symbolin valinta kuvakkeista (kaikki symbolit, kirjain tai numero päälle), ja APRS-kartan asemat näkyvät APRS-symboleilla.
  *Pick the APRS symbol from icons (all symbols, with an overlay letter or number), and stations on the APRS map are shown with APRS symbols.*
- APRS-asetukset viidessä ryhmässä tilamerkkeineen; muutokset tallentuvat automaattisesti. Majakka ja radioviestit käyttävät samaa lähetyspolkua.
  *APRS settings in five groups with status chips; changes are saved automatically. The beacon and radio messages share one transmit path.*
- KISS-palvelin muille ohjelmille (oletusportti 8002), esim. NeoAPRS voi käyttää ohjelman radiota.
  *KISS server for other programs (default port 8002), e.g. NeoAPRS can use the app's radio.*
- Oma AIS-vastaanotin äänikorttiradiolla (AIS, 9600) ja uusi Valvonta-välilehti: laivat ja lentokoneet listoina, hätäkoodihälytykset ja hälytysloki. Kaverit siirtyivät Laitteet-välilehdelle.
  *Own AIS receiver with a sound-card radio (AIS, 9600) and a new Monitoring tab: ships and aircraft as lists, emergency squawk alerts and the alert log. Friends moved to the Devices tab.*
- Kartan jäljet laivoille, lentokoneille ja APRS-asemille (5 min – 6 h), ja lentokoneet liikkuvat kartalla sujuvasti.
  *Map trails for ships, aircraft and APRS stations (5 min – 6 h), and aircraft move smoothly on the map.*
- APRS-viestien merkkilaskuri (67 merkkiä / viesti) ja suunnitellun WWFF-aktivoinnin ilmoitus WWFF:n agendaan.
  *APRS message character counter (67 characters per message) and posting a planned WWFF activation to the WWFF agenda.*

### Korjattu / Fixed

- Laitteet-lista, APRS-viestit ja Palvelut-valikko eivät enää jää tyhjiksi uusien aktivointien takia, eikä yhden näkymän virhe pysäytä muita.
  *The Devices list, APRS messages and the Services menu no longer stay empty because of new activations, and an error in one view no longer stops the others.*
- Äänitaso näytetään kuulluista paketeista, ja ohjelman käynnistämä Direwolf ei jää varaamaan äänikorttia.
  *The audio level is shown from heard packets, and a Direwolf started by the app no longer keeps the sound card busy.*
- Maassa olevan lentokoneen kuvake osoittaa nokan suuntaan.
  *An aircraft on the ground points in its heading direction.*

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
