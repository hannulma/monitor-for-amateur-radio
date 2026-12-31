"""Testisignaalit simuloidulle tikulle (tools/sdrtest/fake_rtlsdr.c) ilman ulkoisia kirjastoja (8-bittinen I/Q).

python3 tools/sdrtest/make_signals.py adsb <tiedosto> [sekuntia]   → kolme lentokonetta Etelä-Suomen yllä, 2,4 MS/s
python3 tools/sdrtest/make_signals.py ft8|ft4 <tiedosto>   → kolmen aseman viestit äänenä (raaka, 48 kHz, 16-bittinen mono, 15 s)
python3 tools/sdrtest/make_signals.py acars <tiedosto> <kHz> [<kHz> …]  → perinteinen ACARS-viesti näin kaukana keskitaajuudesta, 1,2 MS/s
python3 tools/sdrtest/make_signals.py vdl2more <tiedosto>  → yhteydenavaus, maa-asema, sijainti ja osiin jaettu pakattu viesti
python3 tools/sdrtest/make_signals.py vdl2 <tiedosto> <kHz> [<kHz> …]  → ACARS-viesti VDL2-kanavalla näin kaukana keskitaajuudesta, 1,05 MS/s
python3 tools/sdrtest/make_signals.py ais <tiedosto> [sekuntia]   → kolme laivaa Helsingin edustalla, molemmat AIS-kanavat, 1,536 MS/s
"""
import array
import math
import random
import sys

RATE = 2_400_000
PLANES = [("461E2A", "FIN7KL", 60.40, 24.60, 36000, 450, 85), ("4AC9E1", "SAS1734", 60.05, 25.40, 31000, 430, 250),
          ("461F91", "FIN653", 60.32, 24.96, 4000, 180, 40)]


def crc(bits):
    b = list(bits) + [0] * 24
    for i in range(len(bits)):
        if b[i]:
            for k in range(25):
                b[i + k] ^= (0x1FFF409 >> (24 - k)) & 1
    return b[-24:]


def bits(v, n):
    return [(int(v) >> (n - 1 - i)) & 1 for i in range(n)]


def frame(icao, me):
    d = bits(17, 5) + bits(5, 3) + bits(int(icao, 16), 24) + me
    return d + crc(d)


def ident(icao, call):
    cs = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"
    me = bits(4, 5) + bits(3, 3)
    for c in call.ljust(8):
        me += bits(cs.index(c), 6)
    return frame(icao, me)


def nl(lat):
    if abs(lat) >= 87:
        return 1
    return math.floor(2 * math.pi / math.acos(1 - (1 - math.cos(math.pi / 30)) / math.cos(math.pi / 180 * lat) ** 2))


def position(icao, lat, lon, alt, odd):
    dlat = 360 / (60 - odd)
    yz = math.floor(131072 * ((lat % dlat) / dlat) + 0.5)
    rlat = dlat * (yz / 131072 + math.floor(lat / dlat))
    n = max(1, nl(rlat) - odd)
    dlon = 360 / n
    xz = math.floor(131072 * ((lon % dlon) / dlon) + 0.5)
    a = (alt + 1000) // 25
    ac = bits(a >> 4, 7) + [1] + bits(a & 15, 4)
    return frame(icao, bits(11, 5) + [0, 0, 0] + ac + [0, odd] + bits(yz % 131072, 17) + bits(xz % 131072, 17))


def velocity(icao, kt, trk):
    ve, vn = kt * math.sin(math.radians(trk)), kt * math.cos(math.radians(trk))
    me = bits(19, 5) + bits(1, 3) + [0, 0] + bits(0, 3) + [int(ve < 0)] + bits(abs(round(ve)) + 1, 10) + [int(vn < 0)] + bits(abs(round(vn)) + 1, 10)
    return frame(icao, me + [0, 0] + bits(1, 9) + [0, 0] + [0] + bits(1, 7))


def pulse(fr):
    """Kehys → lähettimen verhokäyrä 12 MHz:n näytteinä (0,5 µs = 6 näytettä)."""
    half = [0] * 16
    for i in (0, 2, 7, 9):
        half[i] = 1
    for b in fr:
        half += [1, 0] if b else [0, 1]
    return [h for h in half for _ in range(6)]


def adsb(path, secs=4.0):
    rnd = random.Random(1)
    n = int(RATE * secs)
    env = [0.0] * n
    t, k = 0.05, 0
    while t < secs - 0.01:
        icao, call, la, lo, alt, kt, trk = PLANES[k % 3]
        j = (k // 3) % 6
        fr = ident(icao, call) if j == 0 else velocity(icao, kt, trk) if j == 3 else position(icao, la, lo, alt, j % 2)
        w = pulse(fr)
        s0 = int(t * RATE)
        for i in range(len(w) // 5 + 1):
            seg = w[i * 5:i * 5 + 5]
            if seg and s0 + i < n:
                env[s0 + i] = sum(seg) / 5
        t += 0.02 + rnd.random() * 0.003
        k += 1
    out = bytearray(2 * n)
    ph = 0.0
    for i in range(n):
        ph += 0.05
        a = env[i] * 70
        out[2 * i] = max(0, min(255, int(127.5 + a * math.cos(ph) + rnd.uniform(-3, 3))))
        out[2 * i + 1] = max(0, min(255, int(127.5 + a * math.sin(ph) + rnd.uniform(-3, 3))))
    with open(path, "wb") as f:
        f.write(out)


# ---------------------------------------------------------------- VDL2 (ICAO Annex 10, D8PSK 10500 symbolia/s)
VRATE, SPS = 1_050_000, 100
PREAMBLE = (0, 3, -3, 1, 1, 2, 0, 4, -3, 4, -2, 3, 1, -2, -3, 0)      # tahdistuksen vaiheet, π/4
GRAY = (0, 1, 3, 2, 6, 7, 5, 4)
H = (0b0000000011111111111110000, 0b0011111100001111111101000, 0b1100011100110000111100100, 0b1101101101010011001100010, 0b0110100111100101010100001)


def _crc16(data, c, inv):
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
    return c ^ inv


def _rs_parity(block):
    """RS(255,249) GF(256), polynomi 0x187, ensimmäinen juuri 120."""
    exp, x = [], 1
    for _ in range(255):
        exp.append(x)
        x = (x << 1) ^ (0x187 if x & 0x80 else 0)
    log = {v: i for i, v in enumerate(exp)}
    mul = lambda a, b: exp[(log[a] + log[b]) % 255] if a and b else 0      # noqa: E731
    g = [1]
    for i in range(6):
        g = [a ^ mul(b, exp[(120 + i) % 255]) for a, b in zip(g + [0], [0] + g)]
    r = [0] * 6
    for d in list(block) + [0] * (249 - len(block)):
        f = d ^ r[0]
        r = [a ^ mul(f, c) for a, c in zip(r[1:] + [0], g[1:])]
    return r


def _addr(typ, addr, last):
    v = int(f"{(typ << 24) | addr:028b}"[::-1], 2)
    return bytes([((v >> 7 * i) & 0x7F) << 1 | (1 if last and i == 3 else 0) for i in range(4)])


def acars_frame(icao, reg, flight, label, text, msgno="M01A"):
    """AVLC-kehys (lentokone → maa-asema), jonka sisällä on ACARS-viesti."""
    body = b"2" + reg.rjust(7, ".").encode() + b"\x15" + label.encode() + b"1\x02" + msgno.encode() + flight.encode() + text.encode() + b"\x03"
    c = _crc16(body, 0, 0)
    p = _addr(4, 0x10AB20, False) + _addr(1, int(icao, 16), True) + b"\x10\xff\xff\x01" + body + bytes([c & 255, c >> 8, 0x7F])
    f = _crc16(p, 0xFFFF, 0xFFFF)
    return p + bytes([f & 255, f >> 8])


def xid_frame(icao, dst_airport, lat, lon, alt_ft, gs=0x10AB20):
    """Koneen yhteydenavaus maa-asemaan (XID, Link Establishment): paikka 0,1 asteen ja korkeus 1000 jalan tarkkuudella, määräkenttä."""
    loc = ((round(lat * 10) & 0xFFF) << 12 | round(lon * 10) & 0xFFF).to_bytes(3, "big") + bytes([round(alt_ft / 1000)])
    return _xid(_addr(4, gs, False) + _addr(1, int(icao, 16), True), 0xBF, [(1, b"\x00"), (0x83, dst_airport.encode()), (0x84, loc)])


def gsif_frame(airports, near, lat, lon, gs=0x10AB20):
    """Maa-aseman oma lähetys (GSIF): kentät, joita se palvelee, ja aseman paikka."""
    loc = ((round(lat * 10) & 0xFFF) << 12 | round(lon * 10) & 0xFFF).to_bytes(3, "big")
    return _xid(_addr(7, 0xFFFFFF, False) + _addr(4, gs, True), 0xAF, [(0xC1, airports.encode()), (0xC3, near.encode()), (0xC8, loc)])


def _xid(addr, ctl, params):
    body = b"".join(bytes([i, len(v)]) + v for i, v in params)
    p = addr + bytes([ctl, 0x82, 0xF0]) + len(body).to_bytes(2, "big") + body
    f = _crc16(p, 0xFFFF, 0xFFFF)
    return p + bytes([f & 255, f >> 8])


def _burst(frame):
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    bs, ones = [], 0
    for b in (x >> i & 1 for x in frame for i in range(8)):
        bs.append(b)
        ones = ones + 1 if b else 0
        if ones == 5:
            bs.append(0)
            ones = 0
    bs = flag + bs + flag
    n = len(bs)
    octets = [sum(b << i for i, b in enumerate(bs[k:k + 8])) for k in range(0, n, 8)]
    assert len(octets) <= 249
    fec = _rs_parity(octets)[:2 if len(octets) < 31 else 4 if len(octets) < 68 else 6]
    head = int(f"{n:017b}"[::-1], 2) << 5
    for i, row in enumerate(H):
        head |= (bin(head & row & ~0x1F).count("1") & 1) << (4 - i)
    out = [head >> (24 - i) & 1 for i in range(25)] + [x >> i & 1 for x in octets + fec for i in range(8)]
    lfsr = 0x6959
    for i in range(len(out)):
        b = (lfsr ^ lfsr >> 14) & 1
        lfsr = lfsr >> 1 | b << 14
        out[i] ^= b
    out += [0] * (-len(out) % 3)
    ph = [0] * 6 + list(PREAMBLE)
    for i in range(0, len(out), 3):
        ph.append((ph[-1] + GRAY.index(out[i] << 2 | out[i + 1] << 1 | out[i + 2])) % 8)
    return ph + [ph[-1]] * 4


def _rc(t, a=0.6):
    """Nostettu kosini: ei symbolien välistä vaikutusta näytteenottohetkellä."""
    if abs(t) < 1e-9:
        return 1.0
    d = 1 - (2 * a * t) ** 2
    return math.sin(math.pi * t) / (math.pi * t) * (math.pi / 4 if abs(d) < 1e-9 else math.cos(math.pi * a * t) / d)


def vdl2(path, offs_khz):
    msgs = [("461E2A", "OH-LWA", "AY0007", "H1", "TESTI 1 FL360 ETA 1242"), ("4AC9E1", "SE-RKA", "SK1734", "80", "POSN60120E024560 FL310")]
    vdl2_frames(path, [(acars_frame(*msgs[j % 2], msgno=f"M{j + 1:02d}A"), off) for j, off in enumerate(offs_khz)])


# Julkinen näyte: acars-decoder-typescript (MIT), miam-fixtures.json "v1_deflate_a350_rep216", tunnukset keksittyjä
MIAM = ("22!<<,(/l\"8X0NqZ+!'s.16q5u3#f$E?|78N:\\JhRU\\Ps)o3[uJW9In`*.&])8=LA-0/4,nQQ2XTUp[a@-fUc&ulQnEc]=PCC7*^PGTgf*7b_9gAa4dgi\\jN)b)KdZuU^j+5B\"dI]`U8PidMgolb8fO:20=bu[`_t9Mij\\"
        ".20Q'NfWAMrd[ai';`&4r;R+0c38bI(<</T/4LiO!qb`FJ?V++MVmS=+Hl3..f")


def vdl2_more(path):
    """Yhteydenavaus, maa-aseman tiedot, sijaintiraportti ja kahteen osaan jaettu pakattu tiedosto (MIAM)."""
    a = ("4AC9E1", "SE-RKA", "SK1734")
    half = len(MIAM) // 2
    parts = [f"F007{len(MIAM):06d}261231235900", "S007001" + MIAM[:half], "S007002" + MIAM[half:]]
    vdl2_frames(path, [(gsif_frame("EFHKEFTU", "EFHK", 60.3, 24.9), 125), (xid_frame("461E2A", "EGLL", 60.8, 23.9, 21000), 125),
                       (acars_frame(*a, "38", "/SK1734/311226/E 24.658/N 60.590/15072/-------/      /- 20/21770/ 23/\r\n52/", "M10A"), -75)]
                + [(acars_frame(*a, "MA", t, f"M{11 + i}A"), 125) for i, t in enumerate(parts)])


def vdl2_frames(path, frames):
    k = [_rc(i / SPS - 4) for i in range(8 * SPS)]
    n = int(VRATE * (0.3 + 0.1 * max(3, len(frames) if len(frames) < 4 else len(frames) * 2)))
    gap = 0.1 if len(frames) < 4 else 0.2
    re, im = [0.0] * n, [0.0] * n
    for j, (frame, off) in enumerate(frames):
        ph = _burst(frame)
        s0 = int(VRATE * 0.05) + j * int(VRATE * gap)
        w = 2 * math.pi * off * 1000 / VRATE
        L = (len(ph) + 8) * SPS
        br, bi = [0.0] * L, [0.0] * L
        for i, p in enumerate(ph):
            c, s = math.cos(p * math.pi / 4), math.sin(p * math.pi / 4)
            for q, v in enumerate(k):
                br[i * SPS + q] += c * v
                bi[i * SPS + q] += s * v
        for i in range(min(L, n - s0)):
            c, s = math.cos(w * i), math.sin(w * i)
            re[s0 + i] += br[i] * c - bi[i] * s
            im[s0 + i] += br[i] * s + bi[i] * c
    rnd = random.Random(2)
    out = bytearray(2 * n)
    for i in range(n):
        out[2 * i] = max(0, min(255, int(127.5 + 35 * re[i] + rnd.uniform(-4, 4))))
        out[2 * i + 1] = max(0, min(255, int(127.5 + 35 * im[i] + rnd.uniform(-4, 4))))
    with open(path, "wb") as f:
        f.write(out)


# ---------------------------------------------------------------- perinteinen ACARS (AM, MSK 2400 bittiä/s, sävelet 1200 ja 2400 Hz)
ARATE = 1_200_000


def _odd(b):
    return b | (0 if bin(b).count("1") & 1 else 0x80)


def acars_bits(reg, flight, label, text, msgno="M01A", mode="2", blk="1"):
    """ACARS-lohko bitteinä: esitahdistus, "+*", SYN SYN, SOH, otsikko, teksti, tarkistussumma ja DEL. Merkit parittomalla pariteetilla, alin bitti ensin."""
    body = [_odd(x) for x in (mode + reg.rjust(7, ".")).encode() + b"\x15" + label.encode() + blk.encode() + b"\x02" + msgno.encode() + flight.encode() + text.encode() + b"\x03"]
    c = _crc16(body, 0, 0)
    out = [0xFF] * 16 + [_odd(x) for x in b"+*\x16\x16\x01"] + body + [c & 255, c >> 8, 0x7F]
    return [b >> i & 1 for b in out for i in range(8)]


def acars(path, msgs, rate=ARATE):
    """msgs = [(kHz keskitaajuudesta, bitit)]. Bitti samana kuin edellinen = 2400 Hz, vaihtuva bitti = 1200 Hz (MSK), ja sillä moduloitu kantoaalto."""
    sp = rate // 2400
    n = int(rate * 0.1) + sum(len(b) * sp + int(rate * 0.1) for _, b in msgs)
    re, im = array.array("f", bytes(4 * n)), array.array("f", bytes(4 * n))
    at = int(rate * 0.05)
    for off, bits in msgs:
        ph, prev, w = 0.0, 1, 2 * math.pi * off * 1000 / rate
        for i, b in enumerate(bits):
            d = 2 * math.pi * (2400 if b == prev else 1200) / rate
            prev = b
            for q in range(sp):
                k = i * sp + q
                a = 0.5 * (1 + 0.8 * math.cos(ph))
                re[at + k] = a * math.cos(w * k)
                im[at + k] = a * math.sin(w * k)
                ph += d
        at += len(bits) * sp + int(rate * 0.1)
    rnd = random.Random(3)
    out = bytearray(2 * n)
    for i in range(n):
        out[2 * i] = max(0, min(255, int(127.5 + 45 * re[i] + rnd.uniform(-4, 4))))
        out[2 * i + 1] = max(0, min(255, int(127.5 + 45 * im[i] + rnd.uniform(-4, 4))))
    with open(path, "wb") as f:
        f.write(out)


def acars_demo(path, offs_khz):
    m = [acars_bits("OH-LVA", "AY0302", "16", "//194524,34973,2124,   7.2,N 60.391 E 25.130,", "M21A"), acars_bits("SE-RKB", "SK1770", "10", "TESTI ACARS 131 MHZ", "M22A")]
    acars(path, [(off, m[j % 2]) for j, off in enumerate(offs_khz)])


# ---------------------------------------------------------------- FT8 ja FT4 (GFSK); sävelet laskettu ft8_libillä
FTX = {"ft8": (7680, 2.0, 15.0, (("3140652000000001121052502411530034213140652442354114132567503705647626333140652", 700, 0.25),       # CQ OH2BEA KP20
                                 ("3140652000577647657031415410604323673140652177667267467426452134364726013140652", 1234, 0.12),      # CQ POTA SM0ABC JO89
                                 ("3140652655314017045316505410577537273140652726220304736463254152347540333140652", 2100, 0.06))),     # OH2BEA DL1XYZ JO62
       "ft4": (2304, 1.0, 7.5, (("001321033112330313101030131131213110230133323031101332232311002203223102023310003330100113121323312032010", 700, 0.25),
                                ("001321033010113121003200000101033110230102230130212120212120031102023100213030312332210230322023302232010", 1234, 0.12),
                                ("001322230122100301112221023131333110230103001331131133111333200233023102003011121301231330121211212032010", 2100, 0.06)))}


def ftx(path, kind):
    n, bt, per, msgs = FTX[kind]
    rate, k = 48000, math.pi * math.sqrt(2 / math.log(2))
    pulse = [(math.erf(k * bt * (i / n - 1)) - math.erf(k * bt * (i / n - 2))) / 2 for i in range(3 * n)]
    slot = [0.0] * int(per * rate)
    for tones, f0, amp in msgs:
        t = [int(tones[0]), *map(int, tones), int(tones[-1])]
        ph, at, end = 0.0, rate // 2, len(tones) * n
        for i in range(end):
            s, j = divmod(i, n)
            # kolmen peräkkäisen symbolin pulssit limittyvät
            dev = t[s] * pulse[2 * n + j] + t[s + 1] * pulse[n + j] + (t[s + 2] if s + 2 < len(t) else t[-1]) * pulse[j]
            ph += 2 * math.pi * (f0 / rate + dev / n)
            env = min(1.0, i / (n / 8), (end - i) / (n / 8))
            slot[at + i] += amp * env * math.sin(ph)
    out = array.array("h", (int(max(-1, min(1, x)) * 32767) for x in slot)) * round(15 / per)
    if sys.byteorder == "big":
        out.byteswap()
    with open(path, "wb") as f:
        f.write(out.tobytes())


# ---------------------------------------------------------------- AIS (ITU-R M.1371, GMSK 9600 bit/s)
ARATE, ASPS = 1_536_000, 160
SIX = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"
SHIPS = [(230123250, "FINLANDIA TEST", 60.130, 24.900, 18.4, 201, 60, 0), (230999120, "ROSELLA TEST", 60.105, 25.050, 11.2, 95, 70, 0),
         (230055440, "MERI TEST", 60.150, 24.980, 5.1, 310, 37, 1)]       # MMSI, nimi, paikka, nopeus, suunta, tyyppi, B-luokka


def _six(t, n):
    return [b for c in t.upper().ljust(n, "@")[:n] for b in bits(SIX.index(c), 6)]


def ais_messages():
    """A-luokan sijainti (1) ja alustiedot (5), B-luokan sijainti (18) ja nimi (24 A)."""
    out = []
    for mmsi, name, la, lo, sog, cog, typ, b in SHIPS:
        pos = bits(int(round(lo * 600000)) % (1 << 28), 28) + bits(int(round(la * 600000)) % (1 << 27), 27) + bits(round(cog * 10), 12) + bits(cog, 9)
        if b:
            out.append(bits(18, 6) + [0, 0] + bits(mmsi, 30) + bits(0, 8) + bits(round(sog * 10), 10) + [1] + pos + bits(30, 6) + [0] * 29)
            out.append(bits(24, 6) + [0, 0] + bits(mmsi, 30) + [0, 0] + _six(name, 20) + [0] * 8)
        else:
            out.append(bits(1, 6) + [0, 0] + bits(mmsi, 30) + bits(0, 4) + bits(128, 8) + bits(round(sog * 10), 10) + [1] + pos + bits(30, 6) + [0] * 25)
            out.append(bits(5, 6) + [0, 0] + bits(mmsi, 30) + [0, 0] + bits(9000000 + mmsi % 1000, 30) + _six("OITEST", 7) + _six(name, 20) + bits(typ, 8)
                       + bits(120, 9) + bits(55, 9) + bits(10, 6) + bits(14, 6) + bits(1, 4) + bits(0, 20) + bits(65, 8) + _six("HELSINKI", 20) + [0, 0])
    return out


def ais_texts():
    """Tekstiviestit: turvallisuusviesti kaikille (14) ja yhdelle (12), binääriviestinä lähetetty teksti (8, DAC 1 FI 0) ja tukiasema (4)."""
    head = lambda t, mmsi: bits(t, 6) + [0, 0] + bits(mmsi, 30) + [0, 0]                      # noqa: E731
    pad = lambda x: x + [0] * (-len(x) % 8)                                                  # noqa: E731
    text = lambda t: _six(t, len(t))                                                         # noqa: E731
    return [pad(head(14, 2300050) + text("GALE WARNING GULF OF FINLAND")),
            pad(head(12, SHIPS[0][0]) + bits(SHIPS[1][0], 30) + [0, 0] + text("PASSING ON YOUR PORT SIDE")),
            pad(head(8, SHIPS[2][0]) + bits(1, 10) + bits(0, 6) + [0] + bits(1, 11) + text("HELLO FROM MERI")),
            bits(4, 6) + [0, 0] + bits(2300050, 30) + bits(2026, 14) + bits(12, 4) + bits(28, 5) + bits(9, 5) + bits(30, 6) + bits(15, 6) + [1]
            + _ll(60.155, 24.955) + bits(7, 4) + [0] * 30]


def _ll(lat, lon, nlon=28, div=600000):
    """Pituus- ja leveysaste AIS:n järjestyksessä (pituus ensin)."""
    return bits(int(round(lon * div)) % (1 << nlon), nlon) + bits(int(round(lat * div)) % (1 << (nlon - 1)), nlon - 1)


def ais_more():
    """Pelastusilma-alus (9), kaksi turvalaitetta (21, jälkimmäinen pois paikaltaan ja valossa vika), sää (8, DAC 1 FI 31) ja aikavaraus (20)."""
    head = lambda t, mmsi: bits(t, 6) + [0, 0] + bits(mmsi, 30)                               # noqa: E731

    def aton(mmsi, aid, name, lat, lon, off=0, status=0, virtual=0):
        return (head(21, mmsi) + bits(aid, 5) + _six(name, 20) + [1] + _ll(lat, lon) + [0] * 30 + bits(1, 4) + bits(20, 6) + [off] + bits(status, 8)
                + [0, virtual, 0, 0])
    met = (head(8, 2300050) + [0, 0] + bits(1, 10) + bits(31, 6) + _ll(60.105, 24.975, 25, 60000) + [0] + bits(28, 5) + bits(9, 5) + bits(20, 6)
           + bits(16, 7) + bits(23, 7) + bits(220, 9) + bits(230, 9) + bits(-35 % 2048, 11) + bits(87, 7) + bits(501, 10) + bits(1008 - 799, 9) + bits(1, 2)
           + [0] + bits(54, 7) + bits(1035, 12) + bits(0, 2) + bits(255, 8) + bits(360, 9) + (bits(255, 8) + bits(360, 9) + bits(31, 5)) * 2
           + bits(12, 8) + bits(5, 6) + bits(210, 9) + bits(255, 8) + bits(63, 6) + bits(360, 9) + bits(13, 4) + bits(8, 10) + bits(7, 3) + bits(510, 9) + bits(3, 2) + [0] * 10)
    return [head(9, 111230001) + bits(300, 12) + bits(118, 10) + [1] + _ll(60.19, 24.80) + bits(850, 12) + bits(20, 6) + [0] * 34,
            aton(992300011, 6, "HARMAJA TEST", 60.105, 24.975, status=0b11100010),
            aton(992300012, 24, "POIJU 12 TEST", 60.12, 24.93, off=1, status=0b11100110), met,
            head(20, 2300050) + [0, 0] + bits(200, 12) + bits(5, 4) + bits(7, 3) + bits(750, 11)]


def ais_burst(payload, off, rate=ARATE):
    """Yksi lähetys taajuudella off (Hz) keskitaajuudesta → vaiheet näytteittäin."""
    data = bytes(int("".join(map(str, payload[k:k + 8])).ljust(8, "0"), 2) for k in range(0, len(payload), 8))
    f = _crc16(data, 0xFFFF, 0xFFFF)
    raw = [(x >> k) & 1 for x in data + bytes((f & 255, f >> 8)) for k in range(8)]          # tavut vähiten merkitsevä bitti ensin
    body, ones = [], 0
    for b in raw:
        body.append(b)
        ones = ones + 1 if b else 0
        if ones == 5:
            body.append(0)
            ones = 0
    flag, lv, nrzi = [0, 1, 1, 1, 1, 1, 1, 0], 1, []
    for b in [0, 1] * 12 + flag + body + flag + [0] * 8:
        lv = lv if b else -lv
        nrzi.append(lv)
    sps, bt = rate // 9600, 0.4
    sg = math.sqrt(math.log(2)) / (2 * math.pi * bt)                       # Gaussin suodin, bitteinä
    g = [math.exp(-((k - 1.5 * sps) / sps / sg) ** 2 / 2) for k in range(3 * sps + 1)]
    tot = sum(g)
    # bitin osuus taajuudesta hetkellä k (jana suodatettuna): kertymäfunktion erotus
    cum, acc = [0.0], 0.0
    for x in g:
        acc += x / tot
        cum.append(acc)
    c = lambda k: cum[max(0, min(len(cum) - 1, k))]                       # noqa: E731
    shape = [c(k) - c(k - sps) for k in range(4 * sps + 1)]
    n = len(nrzi) * sps + 3 * sps
    fr = [0.0] * n
    for j, v in enumerate(nrzi):
        for k, x in enumerate(shape):
            if j * sps + k < n:
                fr[j * sps + k] += v * x
    ph, out, w, d = 0.0, [], 2 * math.pi * off / rate, 2 * math.pi * 2400 / rate
    for x in fr:
        ph += w + d * x
        out.append(ph)
    return out


def ais(path, secs=6.0):
    """Kolme laivaa, tekstiviestejä, turvalaitteita ja muita viestejä Helsingin edustalla, lähetykset vuorotellen kanavilla A (161,975) ja B (162,025), keskitaajuus 162,000 MHz."""
    rnd = random.Random(3)
    n = int(ARATE * secs)
    block = bytes(127 + rnd.randint(-1, 2) for _ in range(65521))
    out = bytearray((block * (2 * n // len(block) + 1))[:2 * n])
    msgs, step = ais_messages() + ais_texts() + ais_more(), 0.09
    for k in range(int((secs - 0.2) / step)):
        ph = ais_burst(msgs[k % len(msgs)], -25000 if (k + k // len(msgs)) % 2 else 25000)
        s0 = int((0.05 + k * step) * ARATE)
        for i, x in enumerate(ph):
            out[2 * (s0 + i)] = int(127.5 + 60 * math.cos(x))
            out[2 * (s0 + i) + 1] = int(127.5 + 60 * math.sin(x))
    with open(path, "wb") as f:
        f.write(out)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "adsb":
        adsb(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 4.0)
    elif len(sys.argv) >= 3 and sys.argv[1] in FTX:
        ftx(sys.argv[2], sys.argv[1])
    elif len(sys.argv) >= 4 and sys.argv[1] == "vdl2":
        vdl2(sys.argv[2], [float(x) for x in sys.argv[3:]])
    elif len(sys.argv) >= 4 and sys.argv[1] == "acars":
        acars_demo(sys.argv[2], [float(x) for x in sys.argv[3:]])
    elif len(sys.argv) == 3 and sys.argv[1] == "vdl2more":
        vdl2_more(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "ais":
        ais(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 6.0)
    else:
        sys.exit(__doc__)
