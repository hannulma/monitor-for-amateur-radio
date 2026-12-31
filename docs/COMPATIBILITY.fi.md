# Yhteensopivuus – radiot, TNC:t ja muut laitteet

*In English: [COMPATIBILITY.md](COMPATIBILITY.md)*

Taulukko kertoo, millä laitteilla Monitor for Amateur Radio on todettu toimivaksi. Ohjelmaa ei ole sidottu mihinkään
laitemalliin: kaikki, mikä puhuu KISS:iä, AGWPE:tä tai tavallista äänikorttia, toimii todennäköisesti, vaikka sitä ei
olisi tässä listassa.

**Tila:**

- ✅ **testattu** – kehittäjä on käyttänyt yhdistelmää itse oikealla radiolla.
- 🧪 **kokeellinen** – tuki on tehty laitteen dokumentaation ja testidatan mukaan, mutta oikealla laitteella ei ole vielä kokeiltu.
- 👥 **käyttäjän ilmoittama** – joku käyttäjä on kertonut yhdistelmän toimivan.

Toimiko laitteesi – tai jäikö jokin ongelma? Kerro siitä ohjelman *Lähetä palaute / lokit* -toiminnolla (App-välilehti) tai
GitHubin issueissa, niin taulukko täydentyy. Mainitse radion malli, kaapeli tai TNC, käyttöjärjestelmä ja valittu radiotyyppi.

## APRS-radiot ja TNC:t

| Laite / yhdistelmä | Radiotyyppi ohjelmassa | Vastaanotto | Lähetys | Käyttöjärjestelmä | Tila |
|---|---|---|---|---|---|
| Yaesu FTM-100 + HRI-200 | Äänikortti, packet 1200 (ohjelman oma Direwolf), avaus radion ohjauksella (rigctld) | ✔ | ✔ | Linux (Ubuntu) | ✅ |
| Yaesu FTM-310DE + SCU-20 (DATA-liitin) | Yaesu FTM (vain vastaanotto) | ✔ | – | Linux (Ubuntu) | ✅ – ohje: [FTM-310 + SCU-20 Linuxilla](GUIDE-FTM310-LINUX.fi.md) |
| Yaesu FTM-100/300/400/500 + SCU-20 tai SCU-56 | Yaesu FTM (vain vastaanotto) | ✔ | – | kaikki | 🧪 (sama pakettitulostus kuin FTM-310:ssä) |
| NeoAPRS (radio NeoAPRS:n takana) | KISS TCP | ✔ | ✔ | Linux, Windows, macOS | ✅ |
| Graywolf | KISS TCP | ✔ | ✔ | Windows | ✅ |
| Dire Wolf (erillinen) | KISS TCP tai AGWPE | ✔ | ✔ | kaikki | ✅ (sama Direwolf on ohjelman mukana) |
| Digirig Mobile | Äänikortti, packet 1200, avaus sarjaportin RTS-linjalla; CAT samasta portista | ✔ | ✔ | kaikki | 🧪 – ohje: [Direwolf + Digirig](GUIDE-DIREWOLF-DIGIRIG.fi.md) |
| Digirig Lite / CM108-äänikortti | Äänikortti, packet 1200, avaus äänikortin GPIO:lla | ✔ | ✔ | kaikki | 🧪 – ohje: [Direwolf + Digirig](GUIDE-DIREWOLF-DIGIRIG.fi.md) |
| RTL-SDR-tikku (piiri RTL2832U, viritin esim. R820T2, R828D, E4000 tai FC0013 – FC0013:lla lentokoneet kuuluvat heikommin; merkillä ei ole väliä) | Ohjelma → SDR-tikku: APRS, lentokoneet, niiden viestit, laivat (AIS) tai kuuntelu (2 m ja 70 cm sekä HF, jos tikussa on HF-tulo) | ✔ | – | kaikki | ✅ laivat ja lentokoneiden viestit (tikku RTL2838UHIDIR), muut käytöt 🧪 |
| Airspy R2, Airspy Mini | Ohjelma → SDR-tikku: APRS, lentokoneet, niiden viestit, laivat (AIS) tai kuuntelu (2 m, 70 cm ja HF; alle 24 MHz SpyVerter-muuntimella) | ✔ | – | kaikki | 🧪 |
| SignaLink USB | Äänikortti, packet 1200, VOX | ✔ | ✔ | kaikki | 🧪 |
| LoRa-APRS-laite: ESP32-levy ja CA2RXU:n iGate-ohjelma (TNC-asetuksissa KISS päälle) | KISS TCP (portti 8001) tai KISS TNC sarjaportissa (115200), käyttö LoRa-APRS | ✔ | ✔ | kaikki | 🧪 |
| Mobilinkd TNC (USB tai Bluetooth) | KISS TNC sarjaportissa | ✔ | ✔ | kaikki | 🧪 |
| Kenwood TH-D74 / TH-D75 (KISS-tila) | KISS TNC sarjaportissa | ✔ | ✔ | kaikki | 🧪 |
| Kenwood TM-D710 / TH-D72 | Kenwood TM-D710 / TH-D72 (KISS kytketään automaattisesti) | ✔ | ✔ | kaikki | 🧪 |
| Kantronics KPC-3+ | Kantronics KPC-3+ | ✔ | ✔ | kaikki | 🧪 |
| Kenwood TH-D7, TM-D700, TS-2000 | TNC-2-tekstitila | ✔ | valinnainen | kaikki | 🧪 |
| soundmodem (UZ7HO) | AGWPE | ✔ | ✔ | Windows | 🧪 |
| AIS-vastaanotin (radion 9600 bps -datalähtö) | Äänikortti, AIS | ✔ | – | kaikki | 🧪 |

## Muut laitteet ja palvelut

| Laite | Mihin | Tila |
|---|---|---|
| SharkRF openSPOT3 | Tila, puheryhmä, APRS- ja POCSAG-viestit, profiilien varmuuskopio | ✅ |
| SharkRF openSPOT (1) | Tila ja puheryhmä | ✅ |
| SharkRF openSPOT2 | Tila ja puheryhmä | 🧪 |
| USB-GPS (NMEA, esim. u-blox-tikku) | Oma sijainti | ✅ |
| gpsd | Oma sijainti | 🧪 |
| Hamlib / rigctld (HRI-200:n CAT-silta) | Taajuus, moodi ja lähettimen avaus | ✅ |
| Hamlib / rigctld, muut radiot | Taajuus ja moodi | 🧪 (riippuu Hamlibin radiotuesta) |
| Pat (Winlink, telnet) | Winlink-välilehti ja istunnot lokiin | ✅ |
| WSJT-X / JTDX / MSHV (UDP) | QSO:t lokiin | 🧪 |

## Käyttöjärjestelmät

| Järjestelmä | Paketti | Tila |
|---|---|---|
| Windows 10/11 (x64) | asennusohjelma tai kannettava zip | ✅ |
| macOS 11+ (Apple Silicon ja Intel) | dmg (universal) | ✅ |
| Linux x86_64 (Ubuntu 22.04 tai uudempi) | tar.gz | ✅ |
| Linux arm64 (Raspberry Pi 4/5, 64-bittinen Raspberry Pi OS) | tar.gz | 🧪 (uusi 0.46:ssa) |
| iPad / puhelin selaimella | ohjelman lähiverkkokäyttö (ei omaa asennusta) | ✅ |
