**Vakaa versio 0.32.0.** Kaksisuuntainen iGate, ohje ja vianetsintä ilman tekoälyä sekä neljä uutta kieltä: ruotsi, norja, tanska ja islanti.
*Stable release 0.32.0 – a two-way iGate, help and troubleshooting without AI, and four new languages: Swedish, Norwegian, Danish and Icelandic.*

### Uutta 0.30.0:n jälkeen / New since 0.30.0

- Kaksisuuntainen iGate: valinnainen verkko → radio lähettää radiolla APRS-IS:n viestit asemille, jotka on kuultu radiolla (suoraan tai digin kautta) eivätkä ole itse APRS-IS:ssä. Vain viestit ja kuittaukset, sama viesti kerran, enintään 2–10 viestiä minuutissa; viestin perään lähettäjän tuore sijainti kerran 30 minuutissa APRS-IS:n iGate-ohjeen mukaisesti.
  *Two-way iGate: optional network → radio transmits APRS-IS messages to stations heard on the radio (directly or via a digipeater) that are not on APRS-IS themselves. Only messages and acks, each message once, at most 2–10 messages per minute; after a message the sender's fresh position once per 30 minutes, as the APRS-IS iGate guidelines recommend.*
- iGaten rajaukset kumpaankin suuntaan: estolista ja halutessa vain sallitut kutsut (OH2ABC, OH2ABC-7, OH2ABC-*). Radioamatöörikutsujen tarkistus on aina päällä. Tilassa radioon välitetyt viestit sekä hylätyt asemat suunnan ja syyn kanssa.
  *iGate restrictions in both directions: a block list and optionally only allowed callsigns (OH2ABC, OH2ABC-7, OH2ABC-*). The amateur callsign check is always on. The status lists messages gated to the radio and rejected stations with direction and reason.*
- Ohje ja vianetsintä (?-painike välilehtirivillä, ⋯-valikko tai ?-näppäin): Mistä löydän…? -haku käy läpi asetukset ja ohjetekstit valitulla kielellä ja vie suoraan oikeaan asetukseen. Vianetsinnässä on valmiita aiheita (esim. Viestit eivät tule radioon, Radio ei lähetä, iGate ei välitä): kukin tarkistaa ohjelman tilan ja näyttää, mikä on kunnossa ja mikä vialla, sekä linkin asetukseen. Toimii paikallisesti ilman tekoälyä.
  *Help and troubleshooting (? button in the tab bar, the ⋯ menu or the ? key): Where do I find…? searches the settings and help texts in the selected language and takes you straight to the setting. Troubleshooting has ready-made topics (e.g. Messages don't reach the radio, Radio doesn't transmit, iGate doesn't gate): each checks the program's state and shows what is OK and what is wrong, with a link to the setting. Runs locally without AI.*
- Uudet kielet: ruotsi (Svenska), norja (Norsk bokmål), tanska (Dansk) ja islanti (Íslenska). Käyttöliittymä, ohjelman omat hälytykset, radioon lähtevät vastaukset, APRS-symbolien nimet ja check-in-taulukon ohje. Radioon lähtevät tekstit muunnetaan halutessa ASCII-merkeiksi. Konekäännös – korjausehdotukset ovat tervetulleita palautetoiminnolla.
  *New languages: Swedish (Svenska), Norwegian Bokmål (Norsk), Danish (Dansk) and Icelandic (Íslenska). The user interface, the program's own alerts, replies to the radio, APRS symbol names and the check-in sheet guide. Text to the radio can be converted to ASCII. Machine translation – corrections are welcome through the feedback function.*

### Korjattu / Fixed

- Ilmansuuntien lyhenteet italiaksi (aiemmin englanniksi).
  *Compass direction abbreviations in Italian (previously in English).*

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
