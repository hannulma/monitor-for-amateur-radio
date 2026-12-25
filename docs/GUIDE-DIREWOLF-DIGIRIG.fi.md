# Ohjelman oma Direwolf + Digirig (APRS-lähetys ja -vastaanotto)

*In English: [GUIDE-DIREWOLF-DIGIRIG.md](GUIDE-DIREWOLF-DIGIRIG.md) · Kaikki laitteet: [COMPATIBILITY.fi.md](COMPATIBILITY.fi.md)*

Monitor for Amateur Radion mukana tulee [Dire Wolf](https://github.com/wb2osz/direwolf) -ohjelmistomodeemi. Kun radio on
kytketty tietokoneeseen äänikortin kautta, ohjelma käynnistää Direwolfin itse ja kirjoittaa sen asetukset – mitään
muuta ei tarvitse asentaa. Tämä ohje käyttää [Digirig Mobile](https://digirig.net/) -liitäntää, mutta sama toimii
muillakin CM108/CM119-piirin äänikorteilla (esim. AllScan) ja – lähettimen avausta lukuun ottamatta – millä tahansa
äänikortilla.

> Tila: 🧪 kokeellinen. Direwolfin RTS- ja CM108-avaus ovat vakiintuneita ominaisuuksia, mutta tätä yhdistelmää ei ole vielä testattu
> ohjelman kanssa oikealla Digirigillä. Kerro tuloksesta *Lähetä palaute / lokit* -toiminnolla.

## 1. Kytkentä

- Digirig USB-C → tietokone. Siitä tulee kaksi laitetta: **USB-äänikortti** (CM108) ja **sarjaportti** (CP2102).
- Radion data- tai mikrofoniliitäntä → Digirigin AUDIO-liitin radiokohtaisella kaapelilla (Digirigin sivuilla on
  kytkentäkaaviot useimmille radioille).
- Lähettimen avaus (PTT) riippuu mallista: **Digirig Mobile** avaa lähettimen **sarjaportin RTS-linjalla**,
  **Digirig Lite** äänikortin GPIO-nastalla (CM108).
- Jos radiossa on CAT-ohjaus, kytke myös Digirig Mobilen SERIAL-liitin radioon. Sarjaportin signaalitason (TTL, RS-232,
  CI-V) pitää sopia radioon; se valitaan tilattaessa tai juotossilloilla.

## 2. Linux: oikeudet

**Digirig Mobile** tarvitsee vain oikeuden sarjaporttiin (`dialout`-ryhmä alla). **Digirig Lite:** äänikortin GPIO-avaus käyttää `/dev/hidraw*`-laitetta, jota tavallinen käyttäjä ei oletuksena saa avata. Lisää
udev-sääntö (sama, jota Direwolf itse suosittelee):

```
echo 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0d8c", GROUP="audio", MODE="0660"' | sudo tee /etc/udev/rules.d/99-direwolf-cmedia.rules
```

```
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Varmista, että kuulut `audio`- ja (sarjaportti-PTT:tä varten) `dialout`-ryhmiin:

```
sudo usermod -aG audio,dialout $USER
```

Kirjaudu ulos ja takaisin sisään. Windowsissa ja macOS:ssä erillisiä oikeuksia ei tarvita (macOS kysyy ensimmäisellä
kerralla luvan mikrofoniin).

## 3. Ohjelman asetukset

1. Avaa **APRS → Asetukset → Radio ja yhteydet** ja lisää radio.
2. Radiotyyppi: **Äänikortti, packet 1200 (ohjelman oma Direwolf)**.
3. **Äänikortti (tulo)** ja **Lähtö**: valitse Digirigin USB-äänikortti (Linuxissa yleensä *USB Audio Device* tai
   *USB PnP Sound Device*). Jos sitä ei näy, paina ↻.
4. **Nopeus:** 1200 (VHF/UHF).
5. **Lähettimen avaus:**
   - Digirig Mobile: *Sarjaportin RTS-linjalla* ja Digirigin sarjaportti, esim. `/dev/ttyUSB0` tai `COM5`.
   - Digirig Lite: *Äänikortin GPIO (CM108/CM119, esim. Digirig Lite, AllScan)*. Jätä *CM108-laite* tyhjäksi, jolloin
     Direwolf löytää sen itse.
6. Salli radiolle lähetys ja tallenna.

### CAT-ohjaus saman Digirigin kautta

Tarvitset radion, jolla on CAT-ohjaus, ja [Hamlibin](https://hamlib.github.io/) (Linuxissa paketti `libhamlib-utils`).

1. Valitse radion riviltä **Radion ohjaus: BM Monitor käynnistää rigctld:n**, radiomalli, CAT-portti (sama Digirigin
   sarjaportti kuin lähettimen avauksessa) ja radion CAT-nopeus.
2. Kun portti on sama, ohjelma avaa lähettimen RTS-linjalla radion ohjauksen kautta. Tästä kertoo teksti kenttien alla.
3. Paina **Testaa**. Vastauksessa näkyy radion taajuus, ja radio ilmestyy yläpalkin **Radiot**-valikkoon.

Jos käytät radiota vain ohjaukseen (*Vain radion ohjaus*), valitse kohta **Kaapelin RTS-linja avaa lähettimen (esim.
Digirig Mobile)**. Ilman sitä avoin CAT-portti voi pitää lähettimen päällä. Lähetin voi silti käväistä päällä hetken, kun
ohjaus käynnistyy, joten kokeile ensimmäisen kerran keinokuormaan tai pienellä teholla.

## 4. Äänitasot

1. Viritä radio APRS-taajuudelle (Euroopassa 144,800 MHz) ja odota, että paketteja kuuluu.
2. Radion tilarivillä näkyy kuultujen pakettien **äänitaso**. Hyvä alue on noin **30–70**. Säädä Linuxissa
   **Äänitasot…**-painikkeella (tai `alsamixer`), Windowsissa ja macOS:ssä järjestelmän ääniasetuksista. Älä nosta
   tuloa niin korkealle, että taso on jatkuvasti yli 90.
3. Paina **Testaa lähetys**. Ohjelma lähettää lyhyen tilaviestin. Kuuntele toisella radiolla tai katso
   [aprs.fi](https://aprs.fi/):stä, että paketti meni perille. Jos toinen asema kuulee paketin säröisenä, pienennä
   lähtötasoa; jos ei kuule ollenkaan mutta radio lähettää, nosta sitä.

## Vianetsintä

- **Äänikortti toisen ohjelman käytössä:** vain yksi ohjelma voi käyttää äänikorttia kerrallaan. Sulje NeoAPRS,
  Graywolf, erillinen Direwolf tai fldigi.
- **Radio ei lähetä:** Linuxissa tarkista udev-sääntö ja ryhmät (kohta 2). Katso ohjelman lokista Direwolfin
  virheilmoitus (esim. *Could not open /dev/hidraw…*).
- **Radio menee lähetykselle heti, kun ohjelma käynnistyy:** CAT-portin RTS-linja avaa lähettimen. Valitse *Kaapelin
  RTS-linja avaa lähettimen (esim. Digirig Mobile)*. Tarkista myös, ettei muu ohjelma pidä Digirigin porttia auki.
- **Radio jää lähetykselle:** tarkista, ettei radion VOX ole päällä samaan aikaan kuin GPIO- tai RTS-avaus.
- **Asennuksen tarkistus** App-välilehdellä kertoo Direwolfin ja radion tilan sekä yleisimmät korjaukset.
