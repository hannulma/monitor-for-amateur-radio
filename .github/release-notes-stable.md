**Vakaa versio 0.30.0.** Ohjattu käyttöönotto uusille käyttäjille, asetusten varmuuskopio, ⋯-valikko ja uusien merkintöjen selkeämpi logiikka. iGate välittää verkkoon vain radioamatöörikutsujen paketit.
*Stable release 0.30.0 – a setup wizard for new users, settings backup, a ⋯ menu and clearer "new" markers. The iGate passes only amateur radio callsigns to the network.*

### Uutta 0.29.0:n jälkeen / New since 0.29.0

- Ohjattu käyttöönotto: ensimmäisellä käynnistyksellä ohjelma kysyy kielen ja yksiköt, kutsutunnuksen ja kotisijainnin, seurattavat puheryhmät ja näytettävät välilehdet. Ohjatun käyttöönoton voi käydä uudelleen ⋯-valikosta.
  *Setup wizard: on first start the program asks for language and units, your callsign and home location, the talkgroups to monitor and the tabs to show. It can be run again from the ⋯ menu.*
- Asetusten varmuuskopio (Ohjelma → Asetusten varmuuskopio): asetukset tiedostoon ja palautus tälle tai toiselle koneelle ilman avaimia ja salasanoja.
  *Settings backup (App → Settings backup): save the settings to a file and restore them on this or another computer, without keys and passwords.*
- Välilehtirivin ⋯-valikko: Avaa kaikki osiot, Pienennä kaikki osiot, Näytettävät välilehdet ja Ohjattu käyttöönotto.
  *A ⋯ menu on the tab bar: Expand all sections, Collapse all sections, Visible tabs and Setup wizard.*
- Uudet APRS-viestit, Winlink-viestit, hälytykset ja aktivoinnit merkitään luetuiksi vasta, kun osio on auki; suljetun osion otsikossa näkyy uusien määrä.
  *New APRS messages, Winlink messages, alerts and activations are marked as seen only when their section is open; a collapsed section's heading shows how many are new.*
- Gateway-valvonta (oma Winlink-gateway) siirtyi Laitteet-välilehdelle.
  *Gateway monitoring (your own Winlink gateway) moved to the Devices tab.*

### Korjattu / Fixed

- iGate välittää APRS-IS:ään vain radioamatöörikutsujen paketit: kutsun pitää olla oikean muotoinen ja etuliitteen ITU:n jakama (esim. Q5VAN-7, taktiset nimet ja N0CALL hylätään). Hylätyt näkyvät iGaten tilassa.
  *The iGate passes only packets from amateur radio callsigns to APRS-IS: the callsign must have a valid shape and an ITU-allocated prefix (e.g. Q5VAN-7, tactical names and N0CALL are rejected). Rejected stations are listed in the iGate status.*
- Radion asetukset tallentuvat automaattisesti myös tyyppiä, nopeutta tai lähettimen avausta vaihdettaessa; Äänitasot ja Testaa lähetys eivät enää pyydä tallentamaan.
  *Radio settings are saved automatically also when changing the type, speed or PTT; Audio levels and Test transmit no longer ask you to save first.*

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
