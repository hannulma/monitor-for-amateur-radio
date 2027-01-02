/* Simuloitujen vastaanottimien (fake_rtlsdr.c, fake_airspy.c) yhteinen osa: asetustiedosto, signaalit ja kello. Vain testeihin. MIT.
 *
 * Asetukset tiedostossa, jonka polku on ympäristömuuttujassa FAKE_SDR (rivejä "avain arvo"):
 *   stick <valmistaja>|<tuote>|<sarjanumero>[|<viritin>[|<portti>@<osoite>]]     yksi rivi RTL-SDR-tikkua kohti (viritin: R820T, R828D, FC0013, FC0012, E4000, FC2580)
 *   airspy <sarjanumero> [<nopeus> <nopeus>]     yksi rivi Airspyä kohti (oletus 10000000 2500000 = R2)
 *   fm <Hz> <tiedosto>      16-bittinen monoääni (raaka, 48000 Hz) FM-moduloituna taajuudella, toistetaan
 *   ssb <Hz> <tiedosto>     sama ääni yläsivukaistalla (USB)
 *   iq <Hz> <tiedosto>      valmiit 8-bittiset I/Q-näytteet (1090 MHz: 2,4 MS/s, 162 MHz: 1,536 MS/s, 129–133 MHz: 1,2 MS/s, muut: 1,05 MS/s), kun viritetty taajuus on tämä
 *   noise <0..60>           kohinan voimakkuus (oletus 6)
 *   open -3                 laitteen avaus epäonnistuu tällä libusb-virheellä
 *   lose <n>                laite irtoaa n puskurin jälkeen
 *   fast 1                  ei tahdisteta reaaliaikaan
 *   utc 1                   fm- ja ssb-äänen toisto kellon mukaan: 15 s:n tiedosto alkaa aina UTC-ajan 15 s:n jaksosta (FT8)
 */
#ifndef FAKE_COMMON_H
#define FAKE_COMMON_H
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif

#define MAXSRC 16
static struct { char v[64], p[64], s[64], t[16], port[32]; } sticks[8];
static struct { unsigned long long sn; unsigned rates[2]; } spies[4];
static int n_spies;
static int n_sticks, loaded, open_err, lose_after = -1, fast, utc, n_src;
static double noise_amp = 6.0;
static struct { int kind; double hz; int16_t *a; uint8_t *iq; long n; double phase, pos; double carrier; } src[MAXSRC];

static void *slurp(const char *path, long *len) {
	FILE *f = fopen(path, "rb"); void *b;
	if (!f) { fprintf(stderr, "fake: %s: %s\n", path, strerror(errno)); exit(3); }
	fseek(f, 0, SEEK_END); *len = ftell(f); rewind(f);
	b = malloc(*len + 1); if (fread(b, 1, *len, f) != (size_t)*len) exit(3);
	fclose(f); return b;
}
static void load(void) {
	const char *p = getenv("FAKE_SDR"); char line[600], path[500]; double hz; FILE *f; long n;
	if (loaded) return;
	loaded = 1;
	if (!p || !(f = fopen(p, "r"))) return;
	while (fgets(line, sizeof line, f)) {
		line[strcspn(line, "\r\n")] = 0;
		if (!strncmp(line, "stick ", 6) && n_sticks < 8) {
			char *a = line + 6, *b = strchr(a, '|'), *c = b ? strchr(b + 1, '|') : NULL, *t = c ? strchr(c + 1, '|') : NULL;
			char *u = t ? strchr(t + 1, '|') : NULL;
			if (t) *t++ = 0;
			if (u) *u++ = 0;
			if (b && c && u) snprintf(sticks[n_sticks].port, 32, "%s", u);
			else if (b && c) snprintf(sticks[n_sticks].port, 32, "1-%d@%d", n_sticks + 1, n_sticks + 5);
			if (b && c) { *b = *c = 0; snprintf(sticks[n_sticks].t, 16, "%s", t ? t : "R820T"); snprintf(sticks[n_sticks].v, 64, "%s", a); snprintf(sticks[n_sticks].p, 64, "%s", b + 1); snprintf(sticks[n_sticks].s, 64, "%s", c + 1); n_sticks++; }
		} else if (!strncmp(line, "airspy ", 7) && n_spies < 4) {
			spies[n_spies].rates[0] = 10000000; spies[n_spies].rates[1] = 2500000;
			sscanf(line + 7, "%llx %u %u", &spies[n_spies].sn, &spies[n_spies].rates[0], &spies[n_spies].rates[1]); n_spies++;
		} else if (n_src < MAXSRC && (sscanf(line, "fm %lf %499[^\n]", &hz, path) == 2 || sscanf(line, "ssb %lf %499[^\n]", &hz, path) == 2 || sscanf(line, "iq %lf %499[^\n]", &hz, path) == 2)) {
			void *d = slurp(path, &n);
			src[n_src].kind = line[0]; src[n_src].hz = hz;
			if (line[0] == 'i') { src[n_src].iq = d; src[n_src].n = n; } else { src[n_src].a = d; src[n_src].n = n / 2; }
			n_src++;
		} else if (sscanf(line, "noise %lf", &noise_amp) == 1 || sscanf(line, "open %d", &open_err) == 1 || sscanf(line, "lose %d", &lose_after) == 1 || sscanf(line, "fast %d", &fast) == 1 || sscanf(line, "utc %d", &utc) == 1) { }
	}
	fclose(f);
}
static uint32_t seed = 12345;
static inline double noise(void) { seed = seed * 1664525u + 1013904223u; return ((double)(seed >> 8) / 8388608.0) - 1.0; }
/* Yksi näyte fm- ja ssb-lähteistä ja kohinasta, kun vastaanotin on taajuudella freq (taso: 127 = täysi alue) */
static void mix(double freq, double rate, double *oi, double *oq) {
	double i = noise() * noise_amp, q = noise() * noise_amp; int s;
	for (s = 0; s < n_src; s++) {
		double off = src[s].hz - freq, a, x; long p;
		if (src[s].iq || fabs(off) > rate * 0.5) continue;
		p = (long)src[s].pos; x = src[s].pos - p;
		a = (src[s].a[p] * (1 - x) + src[s].a[(p + 1) % src[s].n] * x) / 32768.0;
		src[s].pos += 48000.0 / rate; if (src[s].pos >= src[s].n) src[s].pos -= src[s].n;
		if (src[s].kind == 'f') {                                    /* FM, deviaatio 3 kHz täydellä äänellä */
			src[s].phase += 2 * M_PI * (off + 3000.0 * a) / rate;
			i += 40 * cos(src[s].phase); q += 40 * sin(src[s].phase);
		} else {                                                      /* USB: ääni kaksikanavaisena analyyttisenä signaalina (Weaver) */
			static double li[MAXSRC][4], lq[MAXSRC][4]; int z; double w = src[s].carrier, ai, aq, c = 1 - exp(-2 * M_PI * 1500.0 / rate);
			src[s].carrier += 2 * M_PI * 1500.0 / rate; if (src[s].carrier > 2 * M_PI) src[s].carrier -= 2 * M_PI;
			ai = a * cos(w); aq = -a * sin(w);
			for (z = 0; z < 4; z++) { ai = li[s][z] += c * (ai - li[s][z]); aq = lq[s][z] += c * (aq - lq[s][z]); }
			src[s].phase += 2 * M_PI * (off + 1500.0) / rate;
			i += 60 * (ai * cos(src[s].phase) - aq * sin(src[s].phase)); q += 60 * (ai * sin(src[s].phase) + aq * cos(src[s].phase));
		}
		if (src[s].phase > 2 * M_PI) src[s].phase -= 2 * M_PI; if (src[s].phase < -2 * M_PI) src[s].phase += 2 * M_PI;
	}
	*oi = i; *oq = q;
}
static double now(void) {
#ifdef _WIN32
	LARGE_INTEGER c, f; QueryPerformanceCounter(&c); QueryPerformanceFrequency(&f); return (double)c.QuadPart / f.QuadPart;
#else
	struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9;
#endif
}
static void nap(double s) {
	if (s <= 0) return;
#ifdef _WIN32
	Sleep((DWORD)(s * 1000));
#else
	usleep((useconds_t)(s * 1e6));
#endif
}
static void utc_align(void) {
	if (utc) {
		int s; double u;
#ifdef _WIN32
		FILETIME f; GetSystemTimeAsFileTime(&f); u = (((uint64_t)f.dwHighDateTime << 32 | f.dwLowDateTime) - 116444736000000000ULL) / 1e7;
#else
		struct timespec t; clock_gettime(CLOCK_REALTIME, &t); u = t.tv_sec + t.tv_nsec / 1e9;
#endif
		for (s = 0; s < n_src; s++) if (src[s].a) src[s].pos = fmod(u * 48000.0, (double)src[s].n);
	}
}
#endif
