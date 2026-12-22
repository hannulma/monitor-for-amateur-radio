# Oma Winlink-packet-gateway (RMS) – ohje

🇬🇧 [English](WINLINK-GATEWAY.md)

Tämä ohje kertoo, mitä oman 2 m:n (tai 70 cm:n) packet-gatewayn perustaminen vaatii ja missä järjestyksessä asiat
kannattaa tehdä. Gateway (RMS, Radio Mail Server) välittää lähialueen asemien Winlink-viestit radiolta internetiin
Winlinkin palvelimille (CMS). Monitor for Amateur Radio ei itse toimi gatewayna, mutta se valvoo gatewaysi tilaa
(Laitteet → Gateway-valvonta) ja kirjaa omat yhteytesi lokiin.

> Gatewayn ylläpito on sitoumus: Winlink edellyttää, että gateway on käytössä ympäri vuorokauden, sen ohjelmat
> pidetään ajan tasalla ja ylläpitäjä lukee gatewayn sähköpostia päivittäin.

## 1. Luvat

**Radiolupa.** Gateway toimii ilman, että radioamatööri valvoo sitä suoraan, joten se on automaattinen asema.

- **Suomessa** automaattinen asema tarvitsee Traficomin erillisen radioluvan. Hakemus tehdään lomakkeella
  **T107** (automaattisen aseman radiolupahakemus radioamatööriliikenteeseen, kohta *Digipeater/node* tai
  *Postbox/cluster*), ja se toimitetaan **SRALin** kautta. Taajuus sovitaan samalla; kysy SRALilta ja paikalliselta
  packet-yhteisöltä, mikä taajuus alueellasi on käytössä.
- **Muissa maissa** tarkista oman maasi viranomaisen ja kansallisen liiton säännöt automaattisille asemille.

Traficomin ohjeen mukaan erillistä lupaa ei tarvita asemalle, jota radioamatööri valvoo suoraan (esim. lyhyt kokeilu,
jossa olet itse koko ajan radion ääressä).

**Winlinkin hyväksyntä (sysop).**

1. Käytä Winlinkiä ensin tavallisena käyttäjänä (esim. Patilla tämän ohjelman Winlink-välilehdeltä).
2. Gatewayn kutsulla (tavallisesti oma kutsu ja SSID **-10**, esim. `OH2ABC-10`) pitää olla oma Winlink-tili ja
   -salasana. Winlinkin hyväksyntä merkitään peruskutsulle (ilman SSID:tä).
3. Kirjaudu winlink.org-sivulle gatewayn kutsulla ja täytä **RMS Authorization request** -lomake
   ([Join the Gateway Sysop Team](https://winlink.org/content/join_gateway_sysop_team)). Lomakkeella hyväksyt
   ylläpitäjän ohjeet (*Sysop Guidelines*).
4. Odota vahvistusviestiä. Ylläpitäjä merkitsee kutsusi hyväksytyksi gatewayksi; ennen sitä Winlinkin palvelimet
   eivät hyväksy gatewaysi yhteyksiä.

## 2. Laitteet

- **Radio** packet-taajuudelle (2 m tai 70 cm), mieluiten erillinen ja jatkuvaan lähetykseen sopiva. Pieni teho ja
  hyvä antenni toimivat paremmin kuin suuri teho.
- **Modeemi:** äänikorttiliitäntä (esim. Digirig, SignaLink tai radion USB-ääni) ja ohjelmallinen TNC
  [Direwolf](https://github.com/wb2osz/direwolf), tai rauta-TNC (KISS).
- **Tietokone** ympärivuorokautiseen käyttöön, esim. Raspberry Pi tai vanha pieni PC, ja **jatkuva internetyhteys**.
- **Varavirta** (UPS) ja automaattinen käynnistys sähkökatkon jälkeen.

## 3. Ohjelmat

| Käyttöjärjestelmä | Gateway-ohjelma | Modeemi |
|---|---|---|
| Linux (myös Raspberry Pi) | **LinBPQ** (G8BPQ) – suositus | Direwolf (KISS tai AGWPE) |
| Windows | **RMS Packet** (Winlinkin oma) tai BPQ32 | Direwolf tai soundmodem (AGWPE) |

**Huom. Linux:** Linuxin ytimen oma AX.25-tuki poistettiin ytimestä huhtikuussa 2026 (Linux 7.1). Vanha
*Linux RMS Gateway* (rmsgw) tarvitsee ytimen AX.25-liitännät, joten se ei toimi uusilla ytimillä. LinBPQ ja Direwolf
toimivat käyttäjätilassa (KISS/AGWPE), eikä ytimen muutos vaikuta niihin.

**LinBPQ:n pääpiirteet** (tarkka ohje: John Wiseman G8BPQ,
[Setting up a Raspberry PI RMS Gateway using LinBPQ](https://www.cantab.net/users/john.wiseman/Documents/LinBPQ_RMSGateway.html)):

1. Asenna Direwolf, aseta `direwolf.conf`-tiedostoon kutsu (`MYCALL OH2ABC-10`), äänilaite ja `MODEM 1200`, ja
   varmista, että Direwolf kuulee taajuuden ja lähettää (PTT).
2. Asenna LinBPQ ja tee `bpq32.cfg`: solmun kutsu, Direwolfin KISS- tai AGWPE-portti radioporttina ja **RMS-portti**
   (CMS-yhteys, gatewayn kutsu ja Winlink-salasana, lokaattori ja taajuus).
3. Käynnistä Direwolf ja LinBPQ automaattisesti (systemd-palvelut, Direwolf ensin).
4. Kokeile toisella asemalla: Patissa yhteys `ax25-agwpe:///OH2ABC-10` (tai Winlink Expressissä packet-yhteys
   gatewaysi kutsuun). Viestin pitää kulkea perille.

**Windowsilla** RMS Packet asennetaan Winlinkin latauksista (*Sysop Programs*) ja kytketään Direwolfiin tai
soundmodemiin AGWPE-yhteydellä. Winlinkin ohje: *RMS Packet Station – Setup* (Winlink FAQ).

## 4. Käyttöönotto ja valvonta

- Gateway ilmoittaa tilansa (kutsu, taajuus, ohjelmaversio, lokaattori) Winlinkiin säännöllisesti, ja se näkyy
  Winlinkin gateway-kartalla ja -listassa ([Live System Information](https://winlink.org/RMSChannels)) muutaman tunnin kuluessa.
- Lisää gateway tähän ohjelmaan: **Laitteet → Gateway-valvonta → Valvottavat gatewayt** (`OH2ABC-10`). Ohjelma
  hälyttää työpöydälle ja halutessasi radioon, jos gateway lakkaa raportoimasta tai putoaa Winlinkin listalta.
- Seuraa gatewayn Winlink-sähköpostia ja Winlinkin ylläpitäjien tiedotteita (*Winlink_Programs_Group*).
- Kerro gatewaysta paikalliselle kerholle ja SRALille, niin muut löytävät sen.

## Lähteet

- Winlink: [Join the Gateway Sysop Team](https://winlink.org/content/join_gateway_sysop_team),
  [Sysop Software](https://winlink.org/node/21)
- G8BPQ: [LinBPQ RMS Gateway](https://www.cantab.net/users/john.wiseman/Documents/LinBPQ_RMSGateway.html)
- Traficom: lomake T107 (automaattinen asema radioamatööriliikenteessä), [lomakkeet.traficom.fi](https://lomakkeet.traficom.fi/)
- AX.25 ja Linux 7.1: [AMPRNet wiki: AX.25 on Linux](https://wiki.ampr.org/wiki/AX.25_on_Linux)
