"""Ohjelman omien tekstien kieli (suomi/englanti/saksa/espanja/ranska/italia/ruotsi/norja/tanska/islanti).

Avaimina ovat suomenkieliset tekstit, joten suomi toimii ilman sanakirjaa. Englanti on tämän
tiedoston EN-sanakirjassa; muut kielet omissa tiedostoissaan (i18n_de.py, i18n_es.py, i18n_fr.py, i18n_it.py, i18n_sv.py, i18n_nb.py, i18n_da.py, i18n_is.py), avaimena
englanninkielinen teksti. Puuttuva käännös → englanti.
Käyttö:  tr("Virheellinen kutsu: {x}", x=call)

Käyttöliittymän (selaimen) käännökset ovat tiedostossa static/i18n.js.
Avoimesta datasta tulevat tekstit (Ilmatieteen laitoksen varoitukset, Digitrafficin
tiedotteet) ovat lähteen kielellä.
"""
from __future__ import annotations

from .i18n_da import DA
from .i18n_de import DE
from .i18n_es import ES
from .i18n_fr import FR
from .i18n_is import IS
from .i18n_it import IT
from .i18n_nb import NB
from .i18n_sv import SV

LANGS = ("fi", "en", "de", "es", "fr", "it", "sv", "nb", "da", "is")
_lang = "fi"


def set_lang(lang: str | None) -> None:
    global _lang
    _lang = lang if lang in LANGS else "fi"


def get_lang() -> str:
    return _lang


def tr(text: str, **kw) -> str:
    out = text
    if _lang != "fi":
        out = EN.get(text, text)
        if _lang == "de":
            out = DE.get(out, out)
        elif _lang == "es":
            out = ES.get(out, out)
        elif _lang == "fr":
            out = FR.get(out, out)
        elif _lang == "it":
            out = IT.get(out, out)
        elif _lang == "sv":
            out = SV.get(out, out)
        elif _lang == "nb":
            out = NB.get(out, out)
        elif _lang == "da":
            out = DA.get(out, out)
        elif _lang == "is":
            out = IS.get(out, out)
    return out.format(**kw) if kw else out


UNITS = ("metric", "imperial")
_units = "metric"
KM_PER_MI = 1.609344


def set_units(units: str | None) -> None:
    global _units
    _units = units if units in UNITS else "metric"


def get_units() -> str:
    return _units


def dist(km: float | None, digits: int = 0) -> str:
    """Etäisyys valitussa yksikössä: '12 km' tai '7 mi'."""
    if km is None:
        return ""
    if _units == "imperial":
        return f"{num(float(km) / KM_PER_MI, digits)} mi"
    return f"{num(float(km), digits)} km"


def num(x: float, digits: int = 1) -> str:
    """Desimaaliluku kielen mukaisella erottimella."""
    s = f"{x:.{digits}f}"
    return s if _lang == "en" else s.replace(".", ",")


# Ilmansuunnat (salamahälytys: "12 km koillisessa")
BEARINGS = {
    "fi": ["pohjoisessa", "koillisessa", "idässä", "kaakossa", "etelässä", "lounaassa", "lännessä", "luoteessa"],
    "en": ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    "de": ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
    "es": ["N", "NE", "E", "SE", "S", "SO", "O", "NO"],
    "fr": ["N", "NE", "E", "SE", "S", "SO", "O", "NO"],
    "it": ["N", "NE", "E", "SE", "S", "SO", "O", "NO"],
    "sv": ["N", "NO", "O", "SO", "S", "SV", "V", "NV"],
    "nb": ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"],
    "da": ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"],
    "is": ["N", "NA", "A", "SA", "S", "SV", "V", "NV"],
}


def bearing(index: int) -> str:
    return BEARINGS[_lang][index % 8]


EN: dict[str, str] = {
    # --- asetukset ja syötteet ---
    "Virheellinen puheryhmä: {p} (sallitut: numerot, * ja ?)": "Invalid talkgroup: {p} (allowed: digits, * and ?)",
    "Sallitut arvot: {v}": "Allowed values: {v}",
    "Virheellinen kutsu tai DMR-ID: {x}": "Invalid callsign or DMR ID: {x}",
    "Virheellinen laitteen ID: {x}": "Invalid device ID: {x}",
    "Virheellinen kutsu: {x} (muoto esim. OH2ABC-7)": "Invalid callsign: {x} (format e.g. OH2ABC-7)",
    "Passcoden pitää olla numero": "The passcode must be a number",
    "Syötteen osoitteen pitää alkaa http:// tai https:// ({url})": "Feed address must start with http:// or https:// ({url})",
    "Anna oma kutsu (APRS-IS-tunnus) ennen kuin otat lähetyksen käyttöön":
        "Enter your own callsign (APRS-IS login) before enabling sending",
    "Virheellinen lokaattori (esim. KP20LE)": "Invalid locator (e.g. KP20LE)",
    "Koordinaatit eivät ole sallitulla alueella": "Coordinates are out of range",
    "Tienumeron pitää olla numero: {x}": "Road number must be a number: {x}",
    "Aseta ensin oma sijainti (koordinaatit tai lokaattori)": "Set your location first (coordinates or locator)",
    "Virheellinen kieli": "Invalid language",
    # --- API-vastaukset ---
    "Lähetys ei ole päällä": "Sending is not enabled",
    "Vastaanottajia ei ole määritetty": "No recipients configured",
    "Anna kutsu tai DMR-ID": "Enter a callsign or DMR ID",
    "Virheellinen parametri": "Invalid parameter",
    "Toiminto kesti liian kauan – yritä uudelleen": "The operation took too long – please try again",
    "Anna puheryhmä": "Enter a talkgroup",
    "Laite ei ole seurattavien listalla": "The device is not on your watch list",
    "Tuntematon toiminto": "Unknown action",
    "Aseta oma APRS-IS-tunnus (APRS-välilehti)": "Set your own APRS-IS login (APRS tab)",
    "APRS-IS-yhteys ei ole auki": "The APRS-IS connection is not open",
    "Passcode ei kelpaa – viestejä ei välitetä": "Invalid passcode – messages are not relayed",
    "Passcode ei kelpaa (unverified) – viestejä ei välitetä": "Invalid passcode (unverified) – messages are not relayed",
    "Lähettäjän pitää olla oma kutsusi tai seurattava kutsu": "The sender must be your own callsign or a watched callsign",
    "Kirjoita viesti": "Type a message",
    "APRS-IS sulki yhteyden": "APRS-IS closed the connection",
    "Rekisteri: {e}": "Registry: {e}",
    "Laitteet: {e}": "Devices: {e}",
    "Monitor for Amateur Radio: testiviesti {t}": "Monitor for Amateur Radio: test message {t}",
    "Testihälytys": "Test alert",
    "Vapaata porttia ei löytynyt": "No free port found",
    # --- BM API ---
    "Toiminto vaatii Brandmeister API-avaimen (Asetukset)": "This action needs a BrandMeister API key (Settings)",
    "API-avain hylättiin tai laite ei ole sinun (HTTP {s})": "API key rejected or the device is not yours (HTTP {s})",
    "Ei löytynyt": "Not found",
    # --- virheiden selitykset ---
    "Varmenteen tarkistus epäonnistui ({host}). ": "Certificate verification failed ({host}). ",
    "Päivitä: pip install --upgrade truststore certifi": "Update: pip install --upgrade truststore certifi",
    "Aikakatkaisu": "Timed out",
    "Yhteysvirhe: {e}": "Connection error: {e}",
    "Palvelin vastasi HTTP {s}": "Server responded HTTP {s}",
    # --- palvelut ---
    "Salamahälytys": "Lightning alert",
    "Säävaroitukset": "Weather warnings",
    "Avaruussää": "Space weather",
    "Revontulihälytys": "Aurora alert",
    "Säteilyvalvonta": "Radiation monitoring",
    "Tieliikennetiedotteet": "Road traffic bulletins",
    "Aseta oma sijainti": "Set your location",
    "Aseta oma sijainti tai valitse koko Suomi (säde 0)": "Set your location or choose all of Finland (radius 0)",
    "Valitse sijainti, maakunta tai tienumero": "Choose a location, region or road number",
    "Magnetometridataa ei saatu": "No magnetometer data received",
    "Säteilydataa ei saatu": "No radiation data received",
    "Liikennetiedotteet (onnettomuudet, häiriöt)": "Traffic announcements (accidents, disruptions)",
    "Tietyöt": "Road works",
    "Painorajoitukset": "Weight restrictions",
    "Erikoiskuljetukset": "Exempted (oversize) transports",
    "maasalama": "ground strike",
    "salama": "lightning",
    "⚡ {kind} {km} {dir}": "⚡ {kind} {km} {dir}",
    "Salama {km} {dir}, {n} iskua/15 min": "Lightning {km} {dir}, {n} strikes/15 min",
    "{n} iskua 15 min aikana {r} säteellä": "{n} strikes in 15 min within {r}",
    "Geomagneettinen myrsky: Kp {kp}": "Geomagnetic storm: Kp {kp}",
    "Revontulikelit VHF:llä mahdollisia, HF-kelit voivat heiketä.":
        "VHF aurora propagation possible, HF conditions may degrade.",
    "Avaruussaa: Kp {kp} - myrsky, revontulikelit mahdollisia": "Space wx: Kp {kp} storm, aurora prop possible",
    "HF-yhteydet voivat katketa auringon puoleisella maapallolla.": "HF radio blackouts possible on the sunlit side of Earth.",
    "NOAA:n ennuste": "NOAA forecast",
    "Auringonpurkaus: röntgenvuo ylitti {c}": "Solar flare: X-ray flux exceeded {c}",
    "Ennuste: K-indeksi {k} odotettavissa": "Forecast: K-index {k} expected",
    " (voimassa {t} UTC asti)": " (valid until {t} UTC)",
    "mahdollisia": "possible",
    "todennäköisiä": "likely",
    "voimakkaita": "strong",
    ", pilvisyys {c}/8": ", cloud cover {c}/8",
    "Revontulet {word}: {name} {rng} nT/h{cl}": "Aurora {word}: {name} {rng} nT/h{cl}",
    "Magneettinen aktiivisuus lähimmällä magnetometrillä ({name}, {km}). VHF-revontulikelit mahdollisia.":
        "Magnetic activity at the nearest magnetometer ({name}, {km}). VHF aurora propagation possible.",
    " (+{n} asemaa)": " (+{n} stations)",
    "Säteily koholla: {name} {dr} µSv/h{more}": "Radiation elevated: {name} {dr} µSv/h{more}",
    "Raja {thr} µSv/h{dist}. Normaali taso Suomessa n. 0,05–0,3 µSv/h. Tarkista tilanne STUK:n sivuilta.":
        "Threshold {thr} µSv/h{dist}. Normal level in Finland approx. 0.05–0.3 µSv/h. Check STUK's website.",
    "tie {roads}": "road {roads}",
    # --- radiokomennot (vastaukset ASCII-muodossa radioon) ---
    "Komennot: TG<nro>, KUKA <kutsu>, NYT, WX, RST, ECHO{extra}": "Commands: TG<no>, WHO <call>, NOW, WX, RST, ECHO{extra}",
    "Tuntematon komento. Laheta OHJE": "Unknown command. Send CMD",
    "Enintään {n} radiota": "At most {n} radios", "Tuntematon radion tyyppi: {x}": "Unknown radio type: {x}",
    "Virheellinen sarjaportti: {x}": "Invalid serial port: {x}", "Virheellinen nopeus: {x}": "Invalid speed: {x}",
    "simuloitu": "simulated", "sarjaportti valitsematta": "no serial port chosen", "Radio {n} ei ole yhteydessä": "Radio {n} is not connected",
    "Ei yhteyttä {h}:{p} ({e})": "No connection to {h}:{p} ({e})", "Yhteys suljettiin ({h}:{p})": "Connection closed ({h}:{p})",
    "Sarjaporttia {p} ei voi avata ({e})": "Cannot open serial port {p} ({e})", "Valitse sarjaportti": "Choose a serial port", "Sarjaportti {p} katkesi ({e})": "Serial port {p} disconnected ({e})", "yhteys estetty – onko ohjelma käynnissä ja portti oikein?": "connection refused – is the program running and the port correct?", "aikakatkaisu": "timeout",
    "Sarjaporttituki puuttuu (pyserial)": "Serial port support is missing (pyserial)",
    "Ei radiota, jolla voi lähettää": "No radio that can transmit", "Yhtään radiota ei ole käytössä": "No radio is in use",
    "Ei lahetyksia seuratuissa ryhmissa": "No transmissions in watched groups",
    "NYT: {x}": "NOW: {x}",
    "{t}: ei uutisia (syötettä ei vielä luettu)": "{t}: no news yet (feed not read yet)",
    "{q}: ei kuultu ohjelman kaynnistyksen jalkeen": "{q}: not heard since the program started",
    "NYT": "NOW",
    "{n}s sitten": "{n}s ago", "{n}min sitten": "{n}min ago", "{n}h sitten": "{n}h ago", "{n}pv sitten": "{n}d ago",
    "{label}: ei liikennettä ohjelman käynnistyksen jälkeen": "{label}: no traffic since the program started",
    # --- check-in ---
    "Asemaa {c} ei ole kuultu tällä kierroksella": "Station {c} has not been heard in this round",
    "Asemaa {c} ei ole kirjattu": "Station {c} has not been logged",
    "Check-in-kierrosta ei ole käynnissä": "No check-in round in progress",
    "Taulukkoon ei saatu yhteyttä: {e}": "Could not connect to the sheet: {e}",
    "Tarkista skriptin osoite ja että verkkosovelluksen käyttöoikeus on \"Kuka tahansa\".":
        "Check the script address and that the web app access is \"Anyone\".",
    "Taulukko vastasi odottamattomasti (HTTP {s}). {h}": "The sheet responded unexpectedly (HTTP {s}). {h}",
    "Taulukko hylkäsi pyynnön": "The sheet rejected the request",
    "Taulukon avainta ei löytynyt – yhdistä uudelleen parituskoodilla": "The sheet key was not found – connect again with a pairing code",
    "Skriptin osoitteen pitää olla muotoa https://script.google.com/macros/s/…/exec": "The script address must look like https://script.google.com/macros/s/…/exec",
    "Taulukko: {e}": "Sheet: {e}",
    "Tunnistus epäonnistui – yhdistä uudelleen uudella parituskoodilla": "Authentication failed – reconnect with a new pairing code",
    "Tietokoneen kello on väärässä – korjaa kello ja yritä uudelleen": "The computer's clock is wrong – fix it and try again",
    "Liikaa pyyntöjä – odota hetki": "Too many requests – wait a moment",
    # --- päivitykset ---
    "Päivityksen tarkistus epäonnistui: {e}": "Update check failed: {e}",
    "Tarkistussumma ei täsmää – päivitystä ei asennettu": "Checksum mismatch – the update was not installed",
    "Tälle alustalle ei ole päivityspakettia": "No update package for this platform",
    "Uutta versiota ei ole": "No new version available",
    "Päivitys on jo käynnissä": "An update is already in progress",
    "Itävalta": "Austria",
    "Belgia": "Belgium",
    "Bosnia ja Hertsegovina": "Bosnia and Herzegovina",
    "Kroatia": "Croatia",
    "Kypros": "Cyprus",
    "Tšekki": "Czechia",
    "Tanska": "Denmark",
    "Viro": "Estonia",
    "Suomi": "Finland",
    "Ranska": "France",
    "Saksa": "Germany",
    "Kreikka": "Greece",
    "Unkari": "Hungary",
    "Islanti": "Iceland",
    "Irlanti": "Ireland",
    "Italia": "Italy",
    "Liettua": "Lithuania",
    "Luxemburg": "Luxembourg",
    "Alankomaat": "Netherlands",
    "Pohjois-Makedonia": "North Macedonia",
    "Norja": "Norway",
    "Puola": "Poland",
    "Portugali": "Portugal",
    "Espanja": "Spain",
    "Ruotsi": "Sweden",
    "Sveitsi": "Switzerland",
    "Ukraina": "Ukraine",
    "Iso-Britannia": "United Kingdom",
    "Keltainen": "Yellow",
    "Oranssi": "Orange",
    "Punainen": "Red",
    "Valitse maa": "Choose a country",
    "Valitse alue: tämän maan varoituksissa ei ole aluerajoja, joten sijaintia ei voi käyttää": "Choose a region: this country's warnings have no area boundaries, so your location cannot be used",
    "Aseta oma sijainti tai valitse alue": "Set your location or choose a region",
    "Tuntematon maa: {c}": "Unknown country: {c}",
    "Revontulet {word}: NOAA-ennuste {p} %{cl}": "Aurora {word}: NOAA forecast {p} %{cl}",
    "NOAA:n OVATION-ennuste: näkyvien revontulien todennäköisyys {r} säteellä. VHF-revontulikelit mahdollisia.": "NOAA OVATION forecast: probability of visible aurora within {r}. VHF aurora propagation possible.",
    "Virheellinen kutsu: {x}": "Invalid callsign: {x}",
    "Brandmeister ei salli tätä toimintoa tälle laitteelle, joten se ei ole tämän API-avaimen tilin laite. Hallintatyökalut piilotettiin; ne saa takaisin valinnalla Oma laite.": "BrandMeister does not allow this action for this device, so it does not belong to the account of this API key. The management tools were hidden; turn on Own device to show them again.",
    "Satelliittien ylilennot": "Satellite passes",
    "🛰 {name} ylittää klo {t} ({m} min)": "🛰 {name} pass at {t} (in {m} min)",
    "Nousu {a} {az1}, korkein {el}° {az2} klo {tca}, lasku {l} {az3}.": "Rise {a} {az1}, max {el}° {az2} at {tca}, set {l} {az3}.",
    "Näkyy taivaalla klo {a}–{b} (korkeimmillaan {el}°).": "Visible in the sky {a}–{b} (up to {el}°).",
    "Taajuudet: {f}.": "Frequencies: {f}.",
    "{name} klo {t} max {el}° {az}": "{name} at {t} max {el}° {az}",
    "näkyy {a}–{b}": "visible {a}–{b}",
    "Virheellinen yksikkö": "Invalid unit",
    "Virheellinen valinta": "Invalid choice",
    "Virheellinen osoite: {x}": "Invalid address: {x}", "Virheellinen kellonaika: {x}": "Invalid time: {x}",
    "Virheellinen netti: {x}": "Invalid net: {x}", "Oma lista": "My list", "Netit": "Nets",
    "{name} alkaa klo {t}": "{name} starts at {t}",
    "Virheellinen palvelin: {x}": "Invalid server: {x}", "Virheellinen arvo: {x}": "Invalid value: {x}",
    "Arvon pitää olla {a}–{b}": "The value must be {a}–{b}",
    "Ei yhteyttä KISS-porttiin {h}:{p} ({e})": "No connection to the KISS port {h}:{p} ({e})",
    "KISS-portti sulki yhteyden": "The KISS port closed the connection",
    "{call} kuuluu taas": "{call} heard again", "APRS-asema kuultiin uudelleen radiotiellä.": "The APRS station was heard on the air again.",
    "{call} hiljentynyt": "{call} has gone silent",
    "APRS-asemaa ei ole kuultu radiotiellä {m} minuuttiin.": "The APRS station has not been heard on the air for {m} minutes.",
    "{call} ei kuulu APRS:ssä ({m} min)": "{call} not heard on APRS ({m} min)",
    "APRS-kuuluvuus": "APRS coverage",
    "Karttatiilten osoitteessa pitää olla {z}, {x} ja {y}": "The map tile URL must contain {z}, {x} and {y}",
    "Avaa": "Open", "Avaa selaimessa": "Open in browser", "Sulje ohjelma": "Quit",
    "valikkoriviltä": "in the menu bar", "ilmaisinalueelta": "in the notification area",
    "Ohjelma toimii taustalla. Avaa ikkuna kuvakkeesta {where}.":
        "The program keeps running in the background. Open the window from the icon {where}.",
    "Palautteen lähetys ei ole vielä käytössä – tallenna paketti ja lähetä se itse.": "Sending feedback is not enabled yet – save the package and send it yourself.",
    "Palautteen lähetys epäonnistui: {e}": "Sending feedback failed: {e}",
    "Vastaanotin vastasi odottamattomasti (HTTP {s})": "The receiver answered unexpectedly (HTTP {s})",
    "Palautteita on lähetetty liikaa – yritä myöhemmin uudelleen": "Too much feedback has been sent – try again later",
    "Paketti on liian suuri – jätä puhelu- ja SMS-lokit pois": "The package is too large – leave out the call and SMS logs",
    "Vastaanotin hylkäsi palautteen": "The receiver rejected the feedback",
    "Kutsu ei kelpaa radiolähetykseen: {x}": "Callsign not valid for radio transmission: {x}",
    "Ei yhteyttä Graywolfiin": "No connection to Graywolf",
    "Ei yhteyttä Graywolfiin – viestiä ei voi lähettää radiolla": "No connection to Graywolf – the message cannot be sent on the radio",
    "Polussa voi olla enintään 8 osaa": "The path can have at most 8 parts",
    "Virheellinen polku: {x}": "Invalid path: {x}",
    "Virheellinen lokaattori: {x}": "Invalid locator: {x}",
    "Virheellinen aika": "Invalid time",
    "Portin pitää olla välillä 1024–65534": "The port must be between 1024 and 65534",
    "HTTPS vaatii cryptography-kirjaston": "HTTPS needs the cryptography library",
    "Käytä salattua osoitetta (https)": "Use the encrypted address (https)",
    "Radion ohjaus ei salli taajuuden vaihtoa (esim. pelkkä lähettimen avaus -silta)": "The radio control does not allow changing the frequency (e.g. a bridge that only keys the transmitter)",
    "Radiolla ei ole radion ohjausta": "This radio has no radio control",
    "Virheellinen taajuus: {x}": "Invalid frequency: {x}",
    "Radio lähettää – yritä hetken päästä": "The radio is transmitting – try again in a moment",
    "Radio ei hyväksynyt taajuutta": "The radio did not accept the frequency",
    "Radion ohjaus: tarkista osoite tai malli ja CAT-portti ({n})": "Radio control: check the address, or the model and CAT port ({n})",
    "ei käyttöoikeutta – Linuxissa lisää käyttäjä dialout-ryhmään, tai portti on toisen ohjelman käytössä": "no permission – on Linux add your user to the dialout group, or another program has the port",
    "toisen ohjelman käytössä": "in use by another program",
    "laitetta ei löydy – onko kaapeli kiinni?": "device not found – is the cable connected?",
    "CAT-portti puuttuu: {n}": "CAT port missing: {n}",
    "Enintään {n} yhteyttä": "At most {n} connections",
    "Kirjoitettu Pattiin ({n} yhteyttä)": "Written to Pat ({n} connections)",
    "Kirjoitettu Pattiin – käynnistä Pat uudelleen, jotta muutokset tulevat voimaan": "Written to Pat – restart Pat for the changes to take effect",
    "Kirjoitettu Pattiin": "Written to Pat",
    "Kommentti on liian pitkä (enintään {n} merkkiä)": "The comment is too long (at most {n} characters)",
    "Kotisijainti puuttuu (Palvelut → Asetukset → Sijainti)": "Home location missing (Services → Settings → Location)",
    "Modeemi ei vastaa osoitteessa {a} – onko ohjelma käynnissä?": "The modem does not answer at {a} – is the program running?",
    "Modeemi vastaa ({a})": "The modem answers ({a})",
    "Modeemi vastaa": "The modem answers",
    "Packet-yhteyksillä (AGWPE ja Kenwood) on Patissa sama radion ohjaus": "Packet connections (AGWPE and Kenwood) share one radio control in Pat",
    "Patin asetuksia ei voitu lukea": "Pat's settings could not be read",
    "Patissa on jo oma yhteys nimeltä {n} – vaihda nimi": "Pat already has its own connection named {n} – change the name",
    "Radio ei vastaa – onko radio päällä ja CAT-portti ja nopeus oikein?": "The radio does not answer – is it on, and are the CAT port and speed right?",
    "Radio vastaa: {f} MHz {m}": "The radio answers: {f} MHz {m}",
    "Radio {n}": "Radio {n}",
    "Radiota ei löydy": "Radio not found",
    "Sarjaportti löytyy ({p}) – Pat avaa sen yhteyden ajaksi": "Serial port found ({p}) – Pat opens it for the connection",
    "Sarjaportti puuttuu: {t}": "Serial port missing: {t}",
    "Sarjaporttia {p} ei löydy": "Serial port {p} not found",
    "Sijaintiraportti lähtevissä – lähtee seuraavalla haulla": "Position report in the outbox – it goes out with the next fetch",
    "Virheellinen yhteyden nimi: {x}": "Invalid connection name: {x}",
    "Yhteyden nimi on jo käytössä: {x}": "Connection name already in use: {x}",
    "Yhteys {n}: taajuus vaatii radion ohjauksen ({t})": "Connection {n}: a frequency needs radio control ({t})",
    "rigctld ei vastaa – onko se käynnissä ja osoite oikein?": "rigctld does not answer – is it running and is the address right?",
    "rigctld-ohjelmaa ei löydy (Hamlib)": "rigctld not found (Hamlib)",
    "Enintään {n} gatewayta": "At most {n} gateways",
    "Tarkistus on jo käynnissä": "A check is already running",
    "Tarkistettu juuri – yritä hetken päästä": "Just checked – try again in a moment",
    "Winlink-gateway {c} ei ole listalla": "Winlink gateway {c} is not listed",
    "Gateway ei ole raportoinut Winlinkiin 48 tuntiin tai sitä ei ole hyväksytty verkkoon.": "The gateway has not reported to Winlink for 48 hours, or it has not been authorized on the network.",
    "Winlink-gateway {c} ei raportoi": "Winlink gateway {c} is not reporting",
    "Viimeisin raportti Winlinkiin {h} tuntia sitten.": "Last report to Winlink {h} hours ago.",
    "Winlink-gateway {c} ei raportoi ({h} h)": "Winlink gateway {c} not reporting ({h} h)",
    "Winlink-gateway {c} toiminnassa taas": "Winlink gateway {c} back in service",
    "Gateway raportoi taas Winlinkiin.": "The gateway is reporting to Winlink again.",
    "Lisää ensin valvottava gateway": "Add a gateway to monitor first",
    "Tuntematon yhteys: {x}": "Unknown connection: {x}",
    "(ei otsikkoa)": "(no subject)",
    "1 uusi viesti": "1 new message",
    "APRS-IS-lähetys on pois päältä (APRS → Asetukset → Yhteydet → APRS-IS-yhteys)": "APRS-IS sending is off (APRS → Settings → Connections → APRS-IS connection)",
    "Otsikko puuttuu": "Subject is missing",
    "Pat ei vastannut osoitteessa {u}": "Pat did not respond at {u}",
    "Pat käynnistetty": "Pat started",
    "Pat käynnistetty (palvelu pat-http)": "Pat started (service pat-http)",
    "Pat on jo käynnissä": "Pat is already running",
    "Pat on toisella koneella – käynnistä se siellä": "Pat is on another computer – start it there",
    "Pat sulkeutui heti – katso {f}": "Pat closed right away – see {f}",
    "Patia ei löydy tältä koneelta": "Pat was not found on this computer",
    "Uusi Winlink-viesti: {f}": "New Winlink message: {f}",
    "Vastaanottaja puuttuu": "Recipient is missing",
    "Viesti on liian pitkä": "The message is too long",
    "Viestiä ei löydy": "Message not found",
    "Virheellinen tiedostonimi": "Invalid file name",
    "Virheellinen viesti": "Invalid message",
    "Yhteys epäonnistui (katso Patin loki)": "Connection failed (see Pat's log)",
    "virhe: {e}": "error: {e}",
    "{n} uutta viestiä": "{n} new messages",
    "(ei signaalitietoa)": "(no signal data)",
    "RST {q}: ei kuultu ohjelman kaynnistyksen jalkeen": "RST {q}: not heard since the app started",
    "RST: kenen raportti? Esim. RST OH2ABC": "RST: whose report? E.g. RST OH2ABC",
    "Raja {thr} µSv/h, {r} säteellä. Safecastin mittarit ovat vapaaehtoisten; tarkista tilanne viranomaisen sivuilta.": "Limit {thr} µSv/h within {r}. Safecast meters are run by volunteers; check the authorities' website.",
    "Safecastissa ei ole tuoreita mittauksia {r} säteellä": "Safecast has no recent readings within {r}",
    "Safecastissa säde on 10–1500 km": "With Safecast the radius is 10–1500 km",
    "Säteily koholla: mediaani {dr} µSv/h ({n} Safecast-asemaa)": "Radiation elevated: median {dr} µSv/h ({n} Safecast stations)",
    "WX: kotisijaintia ei ole asetettu": "WX: home location not set",
    "WX: säätietoa ei saatu": "WX: no weather data",
    "hukka {p}%": "loss {p}%",
    "selkeaa": "clear",
    "pilvista": "cloudy",
    "sumua": "fog",
    "tihkua": "drizzle",
    "sadetta": "rain",
    "lunta": "snow",
    "sadekuuroja": "showers",
    "lumikuuroja": "snow showers",
    "ukkosta": "thunderstorm",
    "Aseta eQSL-salasana": "Set the eQSL password",
    "vastauksessa ei ollut ADIF-tiedostoa": "the response contained no ADIF file",
    "Aseta LoTW-käyttäjätunnus ja salasana": "Set the LoTW username and password",
    "käyttäjätunnus tai salasana ei kelpaa": "username or password not accepted",
    "Haku on jo käynnissä": "A fetch is already running",
    "Tiedostossa ei ollut ADIF-tietueita": "The file contained no ADIF records",
    "Sääntö lisättiin, mutta sitä ei löydy tarkistuksessa": "The rule was added but the check can't find it",
    "Palvelin- ja syöteosoitteita voi muuttaa vain ohjelman omalla koneella.": "Server and feed addresses can only be changed on the program's own computer.",
    "Peruttu": "Cancelled",
    "Väärä salasana": "Wrong password",
    "Tämä toiminto on käytettävissä vain ohjelman omalla koneella.": "This function is only available on the program's own computer.",
    "Salasana": "Password",
    "Kirjaudu sisään": "Please log in",
    "Liian monta väärää yritystä – odota {n} s": "Too many wrong attempts – wait {n} s",
    "Aseta salasana": "Set a password",
    "Salasanan pitää olla vähintään {n} merkkiä": "The password must be at least {n} characters",
    "Kielletty": "Forbidden",
    "Avaimia ja salasanoja voi muuttaa vain ohjelman omalla koneella.": "Keys and passwords can only be changed on the program's own computer.",
    "Kirjaudu": "Log in",
    "Porttia {p} ei voi avata ({e})": "Cannot open port {p} ({e})",
    "Virheellinen portti: {x}": "Invalid port: {x}",
    "Selainkäyttö lähiverkossa. Kirjaudu ohjelman lähiverkkosalasanalla.": "Browser access on the local network. Log in with the program's local network password.",
    "Radiosää": "Propagation",
    "kanavointi todennäköinen": "ducting likely",
    "voimakas": "strong",
    "Tropoarvio: {w}": "Tropo estimate: {w}",
    "VHF/UHF-tropokeli voi parantua noin klo {t} alkaen (oma arvio Open-Meteon ennusteesta).": "VHF/UHF tropo conditions may improve from about {t} (own estimate from the Open-Meteo forecast).",
    "Tropo {w} klo {t}": "Tropo {w} at {t}",
    "{b} auki": "{b} open",
    "Pitkä yhteys omalta alueelta: {c} {km} km (viimeisen 30 min aikana).": "Long path from my area: {c} {km} km (in the last 30 min).",
    "{b} auki: {c} {km} km": "{b} open: {c} {km} km",
    "Aseta oma kutsu (Lokit) tai sijainti (Palvelut)": "Set your callsign (Logs) or location (Services)",
    "Palvelin hylkäsi yhteyden": "The server refused the connection",
    "Palvelin hylkäsi tilauksen": "The server refused the subscription",
    "Aseta aisstream.io-avain": "Set the aisstream.io key",
    "Yhteys suljettu": "Connection closed",
    "oli jo eQSL:ssä": "was already in eQSL",
    "oli jo HamQTH:ssa": "was already in HamQTH",
    "Aseta HamQTH:n API-avain": "Set the HamQTH API key",
    "yksityispuhelu": "private call",
    "Ehdokasta ei löydy": "Candidate not found",
    "Aseta QRZ Logbookin API-avain": "Set the QRZ Logbook API key",
    "API-avain ei kelpaa": "Invalid API key",
    "oli jo QRZ:ssa": "was already in QRZ",
    # --- Web Push ---
    "Laite {call} pois verkosta": "Device {call} went offline",
    "Laite {call} palasi verkkoon": "Device {call} is back online",
    "{who} aktiivinen": "{who} active",
    "APRS-viesti: {c}": "APRS message: {c}",
    "Testi-ilmoitus": "Test notification",
    "Ilmoitukset toimivat tällä laitteella.": "Notifications work on this device.",
    "Tuntematon push-palvelu": "Unknown push service",
    "Virheellinen tilaus": "Invalid subscription",
    "Aktivoinnit": "Activations",
    "{c} aktivoi nyt": "{c} is activating now",
    "Uusi aktivointi: {c}": "New activation: {c}",
    "Suunniteltu aktivointi: {c}": "Planned activation: {c}",
    "JOTA-JOTI alkoi": "JOTA-JOTI has started",
    "Partiolaisten radioviikonloppu on käynnissä sunnuntaihin asti.": "The Scouts' radio weekend is on until Sunday.",
    "JOTA-JOTI viikon päästä": "JOTA-JOTI in a week",
    "Partiolaisten radioviikonloppu alkaa perjantaina {d}.": "The Scouts' radio weekend starts on Friday {d}.",
    "Virheellinen kohde: {x}": "Invalid reference: {x}",
    "Oma kutsu puuttuu (Lokit → Asetukset)": "Your callsign is missing (Logs → Settings)",
    "{c} saapui kohteeseen": "{c} arrived at the reference",
    "Radio {n} on vain vastaanottoon (TNC-2-tekstitila)": "Radio {n} is receive only (TNC-2 text mode)",
    "Odota {n} s ennen seuraavaa ilmoitusta": "Wait {n} s before the next spot",
    "Kohdetta {x} ei löydy POTAsta": "Reference {x} was not found in POTA",
    "POTA ei ottanut ilmoitusta vastaan: {e}": "POTA did not accept the spot: {e}",
    "Aseta vastaanottimen osoite": "Set the receiver address",
    "kaappaus": "hijack",
    "radioyhteys poikki": "radio failure",
    "hätätilanne": "emergency",
    "maassa": "on the ground",
    "{c} squawk {s} ({w})": "{c} squawk {s} ({w})",
    "Lentokoneet": "Aircraft",
    "Varmista tieto: koodi voi olla myös väärin asetettu.": "Verify this: the code may also be set wrongly.",
    "Vastaus on liian suuri": "The response is too large",
    "WWFF ei hyväksynyt ohjelman avainta": "WWFF did not accept the app's key",
    "Sama ilmoitus on jo WWFF:ssä": "The same spot is already in WWFF",
    "Suora WWFF-ilmoitus ei ole käytettävissä tässä asennuksessa – lähetä APSPOTin kautta": "Direct WWFF spotting is not available in this installation – send via APSPOT",
    "Kohdetta {x} ei löydy WWFF:stä": "Reference {x} not found in WWFF",
    "WWFF ei ottanut ilmoitusta vastaan: {e}": "WWFF did not accept the spot: {e}",
    "Virheellinen aika: {x}": "Invalid time: {x}",
    "Alkamisajan pitää olla tulevaisuudessa": "The start time must be in the future",
    "Alkamisaika on liian kaukana (enintään vuoden päähän)": "The start time is too far ahead (at most one year)",
    "Päättymisajan pitää olla alkamisen jälkeen (enintään 7 vrk)": "The end time must be after the start (at most 7 days)",
    "PIN-koodissa pitää olla 4–12 kirjainta tai numeroa": "The PIN code must have 4–12 letters or digits",
    "Virheellinen äänikortti: {x}": "Invalid sound card: {x}",
    "Valitse äänikortti": "Choose a sound card",
    "Lähettimen avaus radion ohjauksella vaatii radion ohjauksen (rigctld)": "Keying with radio control needs radio control (rigctld)",
    "Valitse sarjaportti lähettimen avaukseen": "Choose the serial port for keying",
    "Järjestelmän oletus": "System default",
    "Äänikorttia ei voitu avata – onko se kytketty ja muiden ohjelmien käytöstä vapaa?": "The sound card could not be opened – is it connected and not used by another program?",
    "Äänikortti on toisen ohjelman käytössä (esim. NeoAPRS tai Graywolf)": "The sound card is in use by another program (e.g. NeoAPRS or Graywolf)",
    "Lähettimen avauksen sarjaporttia ei voitu avata": "The serial port for keying could not be opened",
    "Lähettimen avaus: radion ohjaus (rigctld) ei vastaa": "Keying: radio control (rigctld) does not respond",
    "CM108-äänikorttia lähettimen avaukseen ei löydy": "No CM108 sound card found for keying",
    "KISS-portti on varattu": "The KISS port is in use",
    "Direwolf puuttuu tästä asennuksesta (lähdekoodista ajettaessa asenna direwolf)": "Direwolf is missing from this installation (when running from source, install direwolf)",
    "Direwolf pysähtyi (koodi {c}): {t}": "Direwolf stopped (code {c}): {t}",
    "Direwolf ei käynnistynyt": "Direwolf did not start",
    "äänikortti valitsematta": "no sound card chosen",
    "Säätö vaatii amixer-ohjelman (alsa-utils)": "Adjusting needs the amixer program (alsa-utils)",
    "Tason säätö ohjelmasta toimii vain Linuxissa": "Adjusting the level from the app works only on Linux",
    "Säätö epäonnistui": "Adjusting failed",
    "Radio ei ole yhteydessä tai lähetys ei ole sallittu": "The radio is not connected or transmitting is not allowed",
    "Aseta majakan kutsu tai APRS-IS-tunnus": "Set the beacon callsign or the APRS-IS login",
    "Aseta kotisijainti (Palvelut → Sijainti) majakkaa varten": "Set your home location (Services → Location) for the beacon",
    "iGate odottaa APRS-IS-yhteyttä (tunnus ja passcode)": "The iGate waits for the APRS-IS connection (login and passcode)",
    "APRS-IS-yhteys ei ole auki (tunnus ja passcode)": "The APRS-IS connection is not open (login and passcode)",
    "Majakkaa ei lähetetty": "The beacon was not sent",
    "radiolla": "on the radio",
    "Portti {p} on varattu tai ei käytettävissä ({e})": "Port {p} is in use or not available ({e})",
    "Tilaviesti on liian pitkä (enintään {n} merkkiä)": "The status text is too long (at most {n} characters)",
    "Tilaviesti on pois päältä": "The status message is off",
    "Radion taajuutta ei saatu (radion ohjaus)": "Could not read the radio's frequency (radio control)",
    "Tilaviestin teksti puuttuu": "The status text is missing",
    "Tilaviestiä ei lähetetty": "The status message was not sent",
    "Tiedosto ei ole tämän ohjelman asetusten varmuuskopio.": "The file is not a settings backup of this program.",
    "SSID ei ole 0–15": "SSID is not 0–15",
    "ei kutsun muotoinen": "not shaped like a callsign",
    "esimerkkikutsu": "example callsign",
    "etuliitettä ei ole jaettu millekään maalle": "prefix not allocated to any country",
    "estolistalla": "on the block list",
    "ei sallittujen listalla": "not on the allowed list",
    "Raja ylittyi: enintään {n} viestiä minuutissa": "Limit reached: at most {n} messages per minute",
    "Hae ensin karttaluettelo": "Fetch the map list first",
    "Karttaluettelo ei kelpaa": "The map list is not valid",
    "Lataus ei valmistunut: {f}": "Download did not complete: {f}",
    "Lataus keskeytettiin": "Download cancelled",
    "Lataus on jo käynnissä": "A download is already in progress",
    "Levytilaa ei ole tarpeeksi: tarvitaan {n}": "Not enough disk space: {n} needed",
    "Maailmankartta poistetaan viimeisenä": "The world map is deleted last",
    "Tarkistussumma ei täsmää – tiedosto poistettiin: {f}": "Checksum mismatch – the file was deleted: {f}",
    "Tiedosto on odotettua suurempi": "The file is larger than expected",
    "Tuntematon kartta": "Unknown map",
    "Karttoja päivitetään parhaillaan palvelimella – yritä myöhemmin uudelleen: {f}": "Maps are being updated on the server – please try again later: {f}",
    "Valitse GPS:n sarjaportti": "Choose the GPS serial port",
    "Sarjaportti {p} on jo radion {r} käytössä": "Serial port {p} is already used by radio {r}",
    "Portista {p} ei tule NMEA-dataa: tarkista portti (GPS-vastaanotin?)": "No NMEA data from port {p}: check the port (is it the GPS receiver?)",
    "GPS-vastaanotin lakkasi lähettämästä": "The GPS receiver stopped sending",
    "Yhteys katkesi": "Connection lost",
    "GPS-sijainti puuttuu: majakkaa ei lähetetä ennen kuin GPS:llä on sijainti": "No GPS position: the beacon is not sent until the GPS has a fix",
    "Aseta Club Login sähköpostiosoite": "Set the Club Log email address",
    "Aseta Wavelogin osoite ja API-avain": "Set the Wavelog address and API key",
    "Aseta Wavelogin osoite ja asemaprofiili": "Set the Wavelog address and station profile",
    "Club Log hylkäsi tunnukset: {e}. Lähetys on pysäytetty, kunnes muutat sähköpostin, sovellussalasanan tai kutsun.": "Club Log rejected the credentials: {e}. Sending is stopped until you change the email, app password or callsign.",
    "Club Login API-avain puuttuu tästä ohjelmaversiosta": "This app version has no Club Log API key",
    "Monilähetysosoitteen pitää olla 224.0.0.0–239.255.255.255": "The multicast address must be 224.0.0.0–239.255.255.255",
    "Osoite ei vastaa Wavelogin rajapintaa: {e}": "The address does not answer as the Wavelog interface: {e}",
    "UDP-porttia {p} ei voitu avata: {e}. Jos toinen ohjelma (esim. GridTracker tai JTAlert) kuuntelee samaa porttia, käytä monilähetysosoitetta.": "Could not open UDP port {p}: {e}. If another program (e.g. GridTracker or JTAlert) listens on the same port, use a multicast address.",
    "Virheellinen sähköpostiosoite": "Invalid email address",
    "ei JSON-vastausta": "no JSON response",
    "hylätty": "rejected",
    "oli jo lokissa": "was already in the log",
    "ANSRVR sallii ryhmään yhden viestin 30 minuutissa: odota vielä {m} min": "ANSRVR allows one message per group every 30 minutes: wait {m} more min",
    "Aseta oma APRS-IS-tunnus ensin": "Set your APRS-IS login first",
    "Enintään {n} omaa tiedotetta kerrallaan": "At most {n} own bulletins at a time",
    "Ryhmätiedotteen tunnus on 0–9 ja ryhmän nimi enintään 5 kirjainta tai numeroa": "A group bulletin ID is 0–9 and the group name up to 5 letters or digits",
    "Tiedotteen teksti puuttuu": "The bulletin text is missing",
    "Tiedotteen tunnus on 0–9 (tiedote) tai A–Z (ilmoitus)": "The bulletin ID is 0–9 (bulletin) or A–Z (announcement)",
    "Viestin teksti puuttuu": "The message text is missing",
    "Virheellinen ryhmän nimi: {x}": "Invalid group name: {x}",
    "Anna kilpailun tunnus": "Enter the contest ID",
    "Aseta oma kutsu lokin asetuksiin": "Set your own callsign in the log settings",
}
