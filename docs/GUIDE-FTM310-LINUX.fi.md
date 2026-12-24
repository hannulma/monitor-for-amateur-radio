# Yaesu FTM-310 + SCU-20 Linuxilla (vain vastaanotto)

*In English: [GUIDE-FTM310-LINUX.md](GUIDE-FTM310-LINUX.md) · Kaikki laitteet: [COMPATIBILITY.fi.md](COMPATIBILITY.fi.md)*

Yaesun FTM-sarjan APRS-radiot (FTM-100, 300, 310, 400, 500) tulostavat kuulemansa APRS-paketit tekstinä DATA-liittimen
sarjaporttiin. Monitor for Amateur Radio lukee ne ja näyttää asemat kartalla, viestit ja peittoalueen – ilman äänikorttia
ja ilman Direwolfia. Radiolle ei kirjoiteta mitään, joten tällä tavalla ei voi lähettää. Jos haluat myös lähettää, käytä
radion data- tai mikrofoniliitäntää äänikortin kautta (esim. HRI-200 tai Digirig) ja radiotyyppiä
*Äänikortti, packet 1200*.

Ohje on kirjoitettu FTM-310DE:llä ja SCU-20-kaapelilla Ubuntussa. Muut FTM-mallit ja SCU-56 toimivat samalla tavalla;
valikkojen nimet voivat vaihdella hieman.

## 1. Kaapeli

Kytke SCU-20 radion takana olevaan **DATA**-liittimeen ja USB-pää tietokoneeseen. Tarkista, että Linux tunnistaa sen:

```
ls /dev/ttyUSB* /dev/ttyACM*
```

Yleensä portti on `/dev/ttyUSB0`. Jos listassa ei ole mitään, irrota ja kytke kaapeli uudelleen ja katso viestit:

```
sudo dmesg | tail -20
```

## 2. Oikeus sarjaporttiin

Linuxissa tavallinen käyttäjä saa avata sarjaportin, kun hän kuuluu `dialout`-ryhmään:

```
sudo usermod -aG dialout $USER
```

Kirjaudu ulos ja takaisin sisään (tai käynnistä kone uudelleen), jotta ryhmä tulee voimaan. Tarkista:

```
groups
```

Listassa pitää näkyä `dialout`.

## 3. Radion asetukset

1. Kytke APRS päälle ja valitse APRS-taajuus (Euroopassa 144,800 MHz) sille kaistalle, jolla APRS toimii.
2. Avaa radion asetusvalikosta **DATA → COM PORT SETTING**:
   - **SPEED: 9600 bps**
   - **OUTPUT: PACKET**
3. Jos **DATA BAND** -asetus on, valitse kaista, jolla APRS kuunnellaan.

## 4. Ohjelman asetukset

1. Avaa **APRS → Asetukset → Radio ja yhteydet**.
2. Paina **Etsi radioni**. Ohjelma kuuntelee sarjaportit läpi (lähettämättä mitään) ja kertoo, mistä portista tulee
   *Yaesu FTM:n pakettitulostetta*. Lisää löydetty radio yhdellä painalluksella.
3. Tai lisää käsin: radiotyyppi **Yaesu FTM (vain vastaanotto)**, portti `/dev/ttyUSB0`, nopeus **9600**.
4. Tallenna. Radion tilarivillä näkyy *Yhdistetty*, ja kuullut paketit alkavat näkyä, kun radio kuulee APRS-liikennettä.

## Vianetsintä

- **Lupa evätty (Permission denied):** käyttäjä ei vielä kuulu `dialout`-ryhmään tai ryhmä ei ole voimassa – kirjaudu ulos ja sisään.
- **Portti varattu:** toinen ohjelma (esim. CHIRP, NeoAPRS tai `screen`) pitää porttia auki. Sulje se.
- **Yhdistetty, mutta paketteja ei tule:** tarkista, että radiossa OUTPUT on PACKET (ei WAYPOINT) ja nopeus 9600, ja että
  APRS on päällä oikealla taajuudella. Radion näytöllä pitäisi näkyä kuultuja asemia.
- **Brltty vie portin (Ubuntu):** jos `dmesg` kertoo, että `brltty` irrotti laitteen, poista pistenäyttöpalvelu, jota et tarvitse:

  ```
  sudo apt remove brltty
  ```

- **Asennuksen tarkistus:** App-välilehden *Asennuksen tarkistus* kertoo radion tilan ja yleisimmät korjaukset.
