**Vakaa versio 0.50.0.** Kuulunko minä? näyttää, kuka on kuullut omat lähetyksesi. Useampi radio voi nyt lähettää eri kaistoilla, ja APRS-kartalla voit verrata radioitasi. Alla myös 0.47–0.49-sarjojen uudistukset.
*Stable release 0.50.0 – Am I heard? shows who has heard your own transmissions. Several radios can now transmit on different bands, and you can compare your radios on the APRS map. The 0.47–0.49 series features are listed below.*

### Uutta 0.50.0:ssa / New in 0.50.0

- **Kuulunko minä?** (Ohjelma → Kuulunko minä?): yhdestä näkymästä näet, kuka on kuullut omat lähetyksesi. APRS: mitkä digit toistivat pakettisi ja mikä iGate vei ne verkkoon, etäisyyksineen. DMR: viimeisimmät lähetyksesi BrandMeisterissä ja signaalin laatu, jos toistin tai hotspot ilmoittaa sen. HF ja digimoodit: PSK Reporterin ja RBN:n raportit bandeittain. Näkymä ei lähetä mitään.
  *Am I heard? (App → Am I heard?): one view shows who has heard your own transmissions. APRS: which digipeaters repeated your packets and which iGate took them to the network, with distances. DMR: your latest transmissions on BrandMeister and the signal quality if the repeater or hotspot reports it. HF and digital modes: PSK Reporter and RBN reports by band. The view transmits nothing.*
- **Lähetys usealla radiolla:** valitse radiolle käyttö VHF, UHF, HF tai satelliitti. Kun kaistoja on useita, valitset kaistoittain majakan, viestit, lähetyspolun ja sen, millä kaistoilla digi toistaa kuullut paketit, esimerkiksi VHF:ltä UHF:lle. Yhden radion asema toimii kuten ennen.
  *Transmitting with several radios: set the use of each radio to VHF, UHF, HF or satellite. With several bands you choose per band the beacon, messages, transmit path and on which bands the digipeater repeats heard packets, for example from VHF to UHF. A station with one radio works as before.*
- **Satelliittiradio** (145,825 MHz): kuullut paketit menevät kartalle ja verkkoon. Majakka, viestit ja satelliitista kuultujen pakettien toisto maanpäälliselle kaistalle ovat oletuksena pois. Uutta: kerro, miten se toimii.
  *Satellite radio (145.825 MHz): heard packets go to the map and the network. The beacon, messages and repeating packets heard from a satellite on a terrestrial band are off by default. This is new: please tell us how it works.*
- **APRS-kartta radioittain ja radioiden vertailu:** kun radioita on vähintään kaksi, näet, mitä kukin radio kuuli, mitkä asemat kuuli vain se ja kuinka kaukaa suoraan. Näin voi verrata esimerkiksi antenneja.
  *APRS map by radio and radio comparison: with two or more radios you can see what each radio heard, which stations only it heard and how far away it heard directly. Handy for comparing antennas, for example.*
- **Oma iGate odottaa** oman majakkasi kanssa 8 sekuntia ja vie sen verkkoon vain, jos kukaan muu ei vienyt. Näin näet, mitkä muut iGatet kuulevat sinut.
  *Your own iGate waits 8 seconds with your own beacon and takes it to the network only if nobody else did. This way you see which other iGates hear you.*
- **Korjattu:** kahden radion kuulema sama paketti lasketaan vain kerran, ja digi peruu oman toistonsa myös silloin, kun toisen digin toisto kuullaan radiolla, joka antaa paketit tekstinä (Yaesu FTM, TNC-2).
  *Fixed: the same packet heard by two radios is counted only once, and the digipeater cancels its own repeat also when another digipeater's copy is heard with a radio that delivers packets as text (Yaesu FTM, TNC-2).*

### Uutta 0.49.0:ssa / New in 0.49.0

- **Matkavahti** (Palvelut → Matkavahti): kun asemasi liikkuu, ohjelma kertoo edessä olevat tieliikennetiedotteet (Suomi, Ruotsi ja Liettua), liukkaan tien ja säävaroitukset. Tiedot näkyvät autonäkymässä, tulevat puheena ja halutessasi viestinä radioon. Sijainti tulee autonäkymän laitteelta, ohjelman GPS:ltä tai oman radiosi APRS-paketeista. Reittiä ei lasketa, eikä sijaintiasi lähetetä reittipalveluun. Oletuksena pois.
  *Trip watch (Services → Trip watch): when your station is moving, the app tells you about road traffic notices (Finland, Sweden and Lithuania), slippery roads and weather warnings ahead. They are shown in the car view, spoken and, if you like, sent as a message to your radio. The position comes from the car view device, the app's GPS or your own radio's APRS packets. No route is calculated and your position is not sent to a routing service. Off by default.*
- **Signaalin reitti** (Ohjelma → Signaalin reitti): elävä kaavio radioista ohjelman kautta verkkoihin ja palveluihin. Liikkuva piste on paketti, ja katkennut yhteys näkyy punaisena syyn kanssa. Osaa klikkaamalla pääset sen asetuksiin.
  *Signal path (App → Signal path): a live diagram from your radios through the app to the networks and services. A moving dot is a packet, and a broken connection is shown in red with the reason. Click a part to open its settings.*
- **Liettuan tieliikennetiedotteet** (Via Lietuva): tietyöt, vaurioituneet tiet ja sillat sekä nopeus-, leveys- ja painorajoitukset listassa, kartalla ja hälytyksinä. Ajokeli autonäkymässä myös Liettuassa.
  *Lithuanian road traffic notices (Via Lietuva): roadworks, damaged roads and bridges, and speed, width and weight limits in the list, on the map and as alerts. Driving conditions in the car view also in Lithuania.*
- **Asennuksen tarkistus** kertoo, jos tieliikennetiedotteiden maa ei vastaa kotisijaintiasi, ja antaa sarjaportissa olevalle radiolle siihen sopivan ohjeen.
  *The installation check tells you if the road traffic notice country does not match your home location, and gives a fitting fix for a radio on a serial port.*
- **Korjattu:** Ruotsin tieliikennetiedotteiden lähteenä näkyi kartalla Fintraffic, nyt Trafikverket.
  *Fixed: on the map, Swedish road traffic notices showed Fintraffic as their source. It now says Trafikverket.*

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

[Code signing policy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/CODE_SIGNING.md) · [Tietosuoja / Privacy](https://github.com/hannulma/monitor-for-amateur-radio/blob/main/PRIVACY.md)

Ohjelmat eivät (vielä) ole allekirjoitettuja: Windows voi näyttää SmartScreen-varoituksen (*Lisätietoja → Suorita silti*) ja macOS vaatii ensimmäisellä kerralla avaamisen *Järjestelmäasetukset → Tietosuoja ja turvallisuus → Avaa silti*.
*The binaries are unsigned; see README for first-launch instructions.*
