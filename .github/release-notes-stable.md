**Vakaa versio 0.48.0.** Säävaroitusten alueet kartalla, hiljaiset tunnit hälytyksille, Ruotsin kelikamerat ja ajokeli sekä MeteoAlarm-varoitukset kotisijainnin mukaan kaikissa maissa. Alla myös 0.45–0.47-sarjojen uudistukset.
*Stable release 0.48.0 – weather warning areas on the map, quiet hours for alerts, Swedish road cameras and driving conditions, and MeteoAlarm warnings by home location in every country. The 0.45–0.47 series features are listed below.*

### Uutta 0.48.0:ssa / New in 0.48.0

- **Säävaroitukset APRS-kartalla:** uusi taso *Säävaroitukset* näyttää voimassa olevien varoitusten alueet keltaisella, oranssilla ja punaisella (katkoviiva = alkaa myöhemmin). Aluetta klikkaamalla näkyvät kaikki paikkaa koskevat varoitukset. Suomi, MeteoAlarm-maat, Yhdysvallat ja Kanada.
  *Weather warnings on the APRS map: the new Weather warnings layer shows the areas of warnings in force in yellow, orange and red (dashed line = starts later). Click an area to see every warning for that place. Finland, the MeteoAlarm countries, the United States and Canada.*
- **MeteoAlarm kotisijainnin mukaan kaikissa maissa,** esimerkiksi Saksassa, Espanjassa ja Italiassa. Alueen voi halutessaan valita itse. Osassa maista ohjelma lataa aluerajat kerran (noin 31 Mt). **Korjaus:** Ranskassa, Islannissa ja Alankomaissa osa varoituksista jäi aiemmin huomaamatta pois.
  *MeteoAlarm by home location in every country, for example Germany, Spain and Italy. You can still choose a region yourself. For some countries the app downloads the area boundaries once (about 31 MB). Fix: in France, Iceland and the Netherlands some warnings were silently missed before.*
- **Hiljaiset tunnit** (Ohjelma → Hiljaiset tunnit): valitsemanasi aikana hälytyksistä ei tule ilmoituksia, ääntä eikä radioviestejä, ja lopuksi tulee yksi yhteenveto. Punaiset säävaroitukset tulevat aina läpi. Oletuksena pois.
  *Quiet hours (App → Quiet hours): during the period you choose, alerts cause no notifications, sounds or radio messages, and one summary arrives at the end. Red weather warnings always come through. Off by default.*
- **Ruotsin kelikamerat ja ajokeli** (Trafikverket): kamerat APRS-kartalla ja autonäkymässä, ajokeli lähimmältä tiesääasemalta autonäkymässä. Sijaintiasi ei lähetetä.
  *Swedish road cameras and driving conditions (Trafikverket): cameras on the APRS map and in the car view, driving conditions from the nearest road weather station in the car view. Your location is not sent.*
- **Ohjattu käyttöönotto** ehdottaa säävaroitusten, tieliikennetiedotteiden, revontulien ja säteilyn lähteet kotisijaintisi mukaan. Itse valittua lähdettä se ei muuta.
  *The setup wizard suggests the sources for weather warnings, road traffic, aurora and radiation by your home location. It never changes a source you chose yourself.*
- **Säävaroitusten kieli:** ajat (nyt, ma, ti…) näkyvät ohjelman kielellä, ja Ilmatieteen laitoksen varoitukset tulevat ruotsiksi tai englanniksi, kun ohjelman kieli ei ole suomi.
  *Weather warning language: times (now, Mon, Tue…) are shown in the app language, and Finnish Meteorological Institute warnings come in Swedish or English when the app language is not Finnish.*
- **Ohjeet:** viestit radioon ja komennot toimivat DMR-radioiden lisäksi FM-radioilla, joissa on APRS-viestit.
  *Help texts: messages to the radio and commands work with FM radios that have APRS messaging as well as with DMR radios.*

### Uutta 0.47.0:ssa / New in 0.47.0

- **Ohjattu käyttöönotto** kysyy, mihin käytät ohjelmaa (DMR ja BrandMeister, APRS netin kautta tai omalla radiolla, autossa tai tabletilla, yhteydet ja kelit, seuranta ja hälytykset, Winlink). Välilehdet valitaan sen mukaan, puheryhmät kysytään vain DMR-käyttäjältä, ja lopuksi ohjelma listaa juuri sinun tarvitsemasi asetukset – painike vie suoraan oikeaan kohtaan. Käytävissä myös ⋯-valikosta.
  *Setup wizard asks what you use the app for (DMR and BrandMeister, APRS over the internet or with your own radio, in the car or on a tablet, contacts and propagation, monitoring and alerts, Winlink). Tabs are chosen to match, talkgroups are asked only from DMR users, and at the end the app lists the settings you need – each button takes you straight there. Also available from the ⋯ menu.*
- **Säävaroitukset Pohjois-Amerikasta:** Yhdysvaltain sääpalvelu NWS / NOAA ja Environment Canada oman sijainnin mukaan (Palvelut → Säävaroitukset → Lähde).
  *Weather warnings from North America: the US National Weather Service (NWS / NOAA) and Environment Canada by your location (Services → Weather warnings → Source).*
- **Tieliikennetiedotteet Ruotsista** (Trafikverket): Palvelut → Tieliikennetiedotteet → Maa. Säde, tienumerot ja tiedotetyypit kuten Suomessa; listassa, APRS-kartalla, autonäkymässä ja hälytyksinä.
  *Road traffic notices from Sweden (Trafikverket): Services → Road traffic notices → Country. Radius, road numbers and notice types as in Finland; in the list, on the APRS map, in the car view and as alerts.*
- **Salamahälytys koko Pohjolassa ja Baltiassa:** Ilmatieteen laitoksen data kattaa myös Ruotsin, Norjan, Tanskan ja Baltian; merkintä korjattu.
  *Lightning alerts across the Nordic and Baltic countries: the FMI data also covers Sweden, Norway, Denmark and the Baltic states; label corrected.*
- **Asennuksen tarkistus** huomauttaa, jos varoitus-, salama- tai tieliikennelähde ei sovi kotisijaintiin.
  *The installation check points out when the warning, lightning or road traffic source does not fit your home location.*

### Uutta 0.46.0:ssa / New in 0.46.0

- **Linux arm64 (Raspberry Pi 4/5, 64-bittinen Raspberry Pi OS):** oma paketti `…-linux-arm64.tar.gz`, Direwolf mukana; automaattinen päivitys tunnistaa sen. Kokeellinen – kerro, miten se toimii.
  *Linux arm64 (Raspberry Pi 4/5, 64-bit Raspberry Pi OS): a package of its own, `…-linux-arm64.tar.gz`, with Direwolf; automatic update recognises it. Experimental – please tell us how it works.*
- **Laitteen yhdistäminen ilman salasanaa:** lähiverkkokäytön kirjautumissivun *Pyydä hyväksyntä ohjelman koneelta* näyttää nelinumeroisen koodin, ja ohjelman omalle koneelle tulee kysymys samalla koodilla (Salli / Hylkää). Pyyntö vanhenee kahdessa minuutissa.
  *Connecting a device without the password: Ask for approval on the app's computer on the local network sign-in page shows a four-digit code, and the app's own computer gets a prompt with the same code (Allow / Deny). A request expires in two minutes.*
- **Yhteensopivuustaulukko** ([COMPATIBILITY](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/docs/COMPATIBILITY.md)): radiot, TNC:t ja muut laitteet tilalla testattu / kokeellinen / käyttäjän ilmoittama, sekä ohjeet *FTM-310 + SCU-20 Linuxilla* ja *Direwolf + Digirig*.
  *Compatibility table: radios, TNCs and other devices marked tested / experimental / user-reported, plus guides FTM-310 + SCU-20 on Linux and Direwolf + Digirig.*
- Julkaisun Linux-paketit testataan käännöksen jälkeen käynnistämällä ne. Asennusohjelman ja Python-paketin tekijä on nyt OH2BEA.
  *Release Linux packages are smoke-tested by starting them after the build. The installer's and Python package's publisher is now OH2BEA.*

### Uutta 0.45.0:ssa / New in 0.45.0

- **Kevyemmät päivitykset:** ohjelma lähettää selaimelle ensin koko tilan ja sen jälkeen vain muuttuneet osat (demossa noin kymmenesosa aiemmasta), ja piilossa olevaa ikkunaa tai välilehteä ei piirretä turhaan. Hyöty on suurin tableteilla ja lähiverkon kautta.
  *Lighter updates: the app sends the browser the full state first and then only the parts that changed (about a tenth of the data in the demo), and a hidden window or tab is not redrawn needlessly. The benefit is largest on tablets and over the local network.*
- **Kellon tarkistus** (Asennuksen tarkistus) kysyy ajan NTP-aikapalvelimelta; jos NTP on estetty, käytetään kolmen palvelimen mediaania. Aiemmin oikeassa ajassa oleva kello saattoi näkyä sekunteja väärässä olevana.
  *The clock check (Installation check) asks an NTP time server; if NTP is blocked, the median of three servers is used. Previously a correct clock could show as seconds off.*
- **Digipiitterit ja seuratut asemat:** jäljittävän digin välittämät paketit (esim. OH2RDK-7*,WIDE2*) kirjataan digille eikä yleisnimelle WIDE2; vanhat paketit korjataan kerran.
  *Digipeaters and watched stations: packets relayed by a tracing digi (e.g. OH2RDK-7*,WIDE2*) are credited to the digi, not to the alias WIDE2; old packets are corrected once.*
- **APRS-kartta:** rikkinäisen iGaten APRS-IS:ään välittämistä paketeista syntyneet "asemat", joiden kutsuna on polun osa (esim. WIDE2-1), eivät enää tule kartalle.
  *APRS map: "stations" whose callsign is a path element (e.g. WIDE2-1), created from packets a faulty iGate forwarded to APRS-IS, no longer appear.*

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
