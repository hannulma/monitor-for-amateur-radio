**Vakaa versio 0.24.1.** Korjaus GitHubin CodeQL-tarkastuksen havaintoon (automaattitestin tarkistus kirjoitettu tarkemmaksi; ohjelman toimintaan ei muutoksia). Muuten sama kuin 0.24.0:
*Stable release 0.24.1 – fixes a finding from GitHub's CodeQL scan (an automated test's check written more precisely; no change to how the program works). Otherwise the same as 0.24.0:*

**0.24.0:** Ohjelma iPadille ja puhelimeen: kotiruudun sovellus, salattu yhteys (HTTPS), puheryhmän kuuntelu, ilmoitukset sovelluksen ollessa suljettuna ja käyttö kodin ulkopuolelta Tailscalella.
*Stable release 0.24.0 – the program on iPad and phone: a home screen app, an encrypted connection (HTTPS), talkgroup listening, notifications while the app is closed, and use away from home with Tailscale.*

### Uutta 0.22.1:n jälkeen / New since 0.22.1

- **Kotiruudun sovellus "HAM Monitor"** (iPad, iPhone, Android): Safarissa *Jaa → Lisää Koti-valikkoon*. Ohjelma aukeaa koko ruudulle ilman selaimen palkkeja, oma kuvake, näytön reunat ja kosketuskoot huomioitu; leveät taulukot vierittyvät osion sisällä.
- **Salattu yhteys (HTTPS) lähiverkkoon** (Ohjelma → Selainkäyttö lähiverkossa → *Salattu yhteys*): ohjelma luo oman paikallisen varmentajan ja salatun portin (portti + 1); salaamaton osoite ohjaa siihen. Varmentajan asennusohje näkyy ohjelmassa numeroituina vaiheina QR-koodeineen (iPad/iPhone, Android, Windows, macOS) ja varmenteen osoitteet sekä sormenjälki tarkistusta varten.
- **Ilmoitukset puhelimeen ja tablettiin** (Ohjelma → Ilmoitukset puhelimeen ja tablettiin): samat ilmoitukset kuin työpöytäilmoitukset – palvelujen hälytykset, kaverit ja laitteet sekä saapuneet APRS-viestit – myös kun sivu tai sovellus on suljettu. Laitekohtaiset valinnat, testi-ilmoitus ja laitelista. Ilmoitukset kulkevat laitteen valmistajan ilmoituspalvelun kautta päästä päähän salattuina; ohjelman pitää olla käynnissä.
- **Puheryhmän kuuntelu iPadilla:** lähiverkon laitteilla kuuntelu kulkee ohjelman kautta (iPadin Safari ei saanut suoraa yhteyttä BrandMeisterin kuuntelupalveluun); iOS:n äänettömän tilan ja äänen eston käsittely, napautus avaa äänen.
- **Käyttö kodin ulkopuolelta (Tailscale):** ohjelma tunnistaa Tailscalen, näyttää koneen Tailscale-osoitteen ja -nimen osoitelistan alussa ja lisää ne salatun yhteyden varmenteeseen. Ohje ohjelmassa: kotiruudun sovellus Tailscale-osoitteesta toimii kotona ja muualla.
- **Ohje aina päällä olevaan ajoon** README:ssä: systemd-käyttäjäpalvelu Linuxilla, Raspberry Pi, SSH-tunneli asetuksiin.
- Uusi riippuvuus: cryptography (varmenteet ja ilmoitusten salaus).

*Home screen app "HAM Monitor" (iPad, iPhone, Android): Safari Share → Add to Home Screen; full screen without browser bars, its own icon, screen edges and touch sizes respected; wide tables scroll inside their section. Encrypted connection (HTTPS) on the local network (App → Browser access on the local network → Encrypted connection): the program creates its own local certificate authority and an encrypted port (port + 1), and the plain address redirects to it; numbered installation steps with QR codes (iPad/iPhone, Android, Windows, macOS), the certificate's addresses and fingerprint. Notifications to phone and tablet (App → Notifications to phone and tablet): the same notifications as desktop notifications – service alerts, friends and devices, incoming APRS messages – even when the page or app is closed; per-device choices, a test notification and a device list; end-to-end encrypted through the device maker's push service; the program must be running. Talkgroup listening on iPad: on LAN devices listening goes through the program (iPad Safari could not connect to BrandMeister's listening service directly); iOS silent mode and audio blocking handled, tap to unlock audio. Use away from home (Tailscale): the program detects Tailscale, lists the computer's Tailscale address and name first and adds them to the certificate; in-app guide – a home screen app added from the Tailscale address works at home and away. Always-on guide in the README: systemd user service on Linux, Raspberry Pi, SSH tunnel to the settings. New dependency: cryptography (certificates and notification encryption).*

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
