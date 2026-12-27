"""Testisignaalit simuloidulle tikulle (tools/sdrtest/fake_rtlsdr.c): ADS-B-näytteet 2,4 MS/s ilman ulkoisia kirjastoja.

python3 tools/sdrtest/make_signals.py adsb <tiedosto> [sekuntia]   → kolme lentokonetta Etelä-Suomen yllä (8-bittinen I/Q)
"""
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


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "adsb":
        sys.exit(__doc__)
    adsb(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 4.0)
