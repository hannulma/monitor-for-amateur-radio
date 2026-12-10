"""Radioamatöörikutsun tarkistus iGaten välitykseen (radio ↔ APRS-IS).

Välitetään vain asemat, joiden tunnus on radioamatöörikutsun muotoinen ja jonka etuliite kuuluu ITU:n
jakamaan kutsulohkoon (radiomääräysten liite 42). Esimerkiksi Q-sarja (Q-koodit) ei kuulu kenellekään,
joten Q5VAN-7 hylätään. Taktiset nimet (WIDE1, BEACON), CWOP-sääasemat (CW1234) ja esimerkkikutsut (N0CALL)
eivät myöskään kelpaa. Tarkistus ei voi todeta, onko kutsu oikeasti myönnetty – vain että se voi olla.
"""
from __future__ import annotations

import re

# Kirjaimet, joiden koko sarja on jaettu yhdelle maalle: kirjain + numero kelpaa (esim. G4ABC, K1ABC, R2ABC).
_WHOLE = set("BFGIKMNRW")
# Kirjain + numero -lohkot (A2 Botswana … Z8 Etelä-Sudan; Z6 Kosovo DXCC:n mukaan).
_LETTER_DIGIT = set(
    "A2 A3 A4 A5 A6 A7 A8 A9 C2 C3 C4 C5 C6 C7 C8 C9 D2 D3 D4 D5 D6 D7 D8 D9 E2 E3 E4 E5 E6 E7 "
    "H2 H3 H4 H6 H7 H8 H9 J2 J3 J4 J5 J6 J7 J8 L2 L3 L4 L5 L6 L7 L8 L9 P2 P3 P4 P5 "
    "S2 S5 S6 S7 S8 S9 T2 T3 T4 T5 T6 T7 T8 V2 V3 V4 V5 V6 V7 V8 Y2 Y3 Y4 Y5 Y6 Y7 Y8 Y9 Z2 Z3 Z6 Z8".split())
# Esimerkki- ja oletustunnukset, jotka näyttävät kutsuilta.
_FAKE = {"N0CALL", "NOCALL", "MYCALL", "N0NE"}
# Kutsun rakenne: etuliite (1–3 merkkiä) + numero + tunnusosa (0–3 merkkiä + kirjain), yhteensä enintään 6 (AX.25).
_SHAPE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z]$")
_SSID = re.compile(r"^(?:[0-9]|1[0-5])$")


def _prefix_ok(base: str) -> bool:
    a, b = base[0], base[1]
    if a == "Q" or a in "01":
        return False                     # Q-sarjaa ei ole jaettu; 0- ja 1-alkuisia lohkoja ei ole
    if a.isdigit():
        return b.isalpha()               # 2A–9Z: kaikki jaettu (2 = Iso-Britannia)
    if b.isalpha():
        return True                      # kaksi kirjainta: kaikki jaettu Q-sarjaa lukuun ottamatta
    return a in _WHOLE or (a + b) in _LETTER_DIGIT


def check(call: str) -> str | None:
    """None = kelpaa; muuten syy (lyhyt suomenkielinen avain tr():lle)."""
    c = str(call or "").strip().upper()
    base, _, ssid = c.partition("-")
    if ssid and not _SSID.match(ssid):
        return "SSID ei ole 0–15"
    if len(base) > 6 or not _SHAPE.match(base):
        return "ei kutsun muotoinen"
    if base in _FAKE:
        return "esimerkkikutsu"
    if not _prefix_ok(base):
        return "etuliitettä ei ole jaettu millekään maalle"
    return None


def is_ham_call(call: str) -> bool:
    return check(call) is None
