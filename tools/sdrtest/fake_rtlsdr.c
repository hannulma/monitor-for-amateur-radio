/* Simuloitu RTL-SDR-tikku testejä varten: sama rajapinta kuin librtlsdr:ssä, mutta näytteet lasketaan tiedostoista.
 * Käännetään rtl_test-, rtl_fm- ja rtl_sdr-ohjelmiin librtlsdr:n tilalle (tools/build_sdr.sh <kansio> fake), jolloin koko ketju
 * tikusta karttaan voidaan ajaa oikeilla ohjelmilla ilman laitetta. Ei koskaan mukaan julkaisuun.
 *
 * Asetukset tiedostossa, jonka polku on ympäristömuuttujassa FAKE_SDR (rivejä "avain arvo"):
 *   stick <valmistaja>|<tuote>|<sarjanumero>     yksi rivi tikkua kohti
 *   fm <Hz> <tiedosto>      16-bittinen monoääni (raaka, 48000 Hz) FM-moduloituna taajuudella, toistetaan
 *   ssb <Hz> <tiedosto>     sama ääni yläsivukaistalla (USB)
 *   iq <Hz> <tiedosto>      valmiit 8-bittiset I/Q-näytteet (2,4 MS/s), kun viritetty taajuus on tämä
 *   noise <0..60>           kohinan voimakkuus (oletus 6)
 *   open -3                 tikun avaus epäonnistuu tällä libusb-virheellä
 *   lose <n>                tikku irtoaa n puskurin jälkeen
 *   fast 1                  ei tahdisteta reaaliaikaan
 *   utc 1                   fm- ja ssb-äänen toisto kellon mukaan: 15 s:n tiedosto alkaa aina UTC-ajan 15 s:n jaksosta (FT8)
 */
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

typedef void (*rtlsdr_read_async_cb_t)(unsigned char *buf, uint32_t len, void *ctx);
typedef struct rtlsdr_dev { uint32_t freq, rate; int direct; volatile int stop, testmode; uint8_t cnt; } rtlsdr_dev_t;
enum rtlsdr_tuner { RTLSDR_TUNER_UNKNOWN = 0, RTLSDR_TUNER_R820T = 5 };

#define MAXSRC 8
static struct { char v[64], p[64], s[64]; } sticks[8];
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
			char *a = line + 6, *b = strchr(a, '|'), *c = b ? strchr(b + 1, '|') : NULL;
			if (b && c) { *b = *c = 0; snprintf(sticks[n_sticks].v, 64, "%s", a); snprintf(sticks[n_sticks].p, 64, "%s", b + 1); snprintf(sticks[n_sticks].s, 64, "%s", c + 1); n_sticks++; }
		} else if (n_src < MAXSRC && (sscanf(line, "fm %lf %499[^\n]", &hz, path) == 2 || sscanf(line, "ssb %lf %499[^\n]", &hz, path) == 2 || sscanf(line, "iq %lf %499[^\n]", &hz, path) == 2)) {
			void *d = slurp(path, &n);
			src[n_src].kind = line[0]; src[n_src].hz = hz;
			if (line[0] == 'i') { src[n_src].iq = d; src[n_src].n = n; } else { src[n_src].a = d; src[n_src].n = n / 2; }
			n_src++;
		} else if (sscanf(line, "noise %lf", &noise_amp) == 1 || sscanf(line, "open %d", &open_err) == 1 || sscanf(line, "lose %d", &lose_after) == 1 || sscanf(line, "fast %d", &fast) == 1 || sscanf(line, "utc %d", &utc) == 1) { }
	}
	fclose(f);
}
uint32_t rtlsdr_get_device_count(void) { load(); return n_sticks; }
const char *rtlsdr_get_device_name(uint32_t i) { return i < (uint32_t)n_sticks ? "Generic RTL2832U OEM" : ""; }
int rtlsdr_get_device_usb_strings(uint32_t i, char *m, char *p, char *s) {
	load(); if (i >= (uint32_t)n_sticks) return -2;
	if (open_err == -3 || open_err == -12) return open_err;
	if (m) strcpy(m, sticks[i].v); if (p) strcpy(p, sticks[i].p); if (s) strcpy(s, sticks[i].s);
	return 0;
}
int rtlsdr_open(rtlsdr_dev_t **d, uint32_t i) {
	load(); if (i >= (uint32_t)n_sticks) return -1;
	if (open_err == -6) { fprintf(stderr, "usb_claim_interface error -6\n"); return -6; }
	if (open_err) { fprintf(stderr, "usb_open error %d\n", open_err); return open_err; }
	*d = calloc(1, sizeof **d); (*d)->rate = 2048000;
	fprintf(stderr, "Found Rafael Micro R820T tuner\n");
	return 0;
}
int rtlsdr_close(rtlsdr_dev_t *d) { free(d); return 0; }
int rtlsdr_set_center_freq(rtlsdr_dev_t *d, uint32_t f) { d->freq = f; return 0; }
int rtlsdr_set_sample_rate(rtlsdr_dev_t *d, uint32_t r) { d->rate = r; return 0; }
int rtlsdr_set_direct_sampling(rtlsdr_dev_t *d, int on) { d->direct = on; return 0; }
int rtlsdr_set_offset_tuning(rtlsdr_dev_t *d, int on) { (void)d; (void)on; return 0; }
int rtlsdr_set_tuner_gain_mode(rtlsdr_dev_t *d, int m) { (void)d; (void)m; return 0; }
int rtlsdr_set_tuner_gain(rtlsdr_dev_t *d, int g) { (void)d; (void)g; return 0; }
int rtlsdr_set_freq_correction(rtlsdr_dev_t *d, int p) { (void)d; (void)p; return 0; }
int rtlsdr_set_bias_tee(rtlsdr_dev_t *d, int on) { (void)d; (void)on; return 0; }
int rtlsdr_set_testmode(rtlsdr_dev_t *d, int on) { d->testmode = on; return 0; }
int rtlsdr_get_tuner_type(rtlsdr_dev_t *d) { (void)d; return RTLSDR_TUNER_R820T; }
int rtlsdr_get_tuner_gains(rtlsdr_dev_t *d, int *g) {
	static const int t[] = {0, 9, 14, 27, 37, 77, 87, 125, 144, 157, 166, 197, 207, 229, 254, 280, 297, 328, 338, 364, 372, 386, 402, 421, 434, 439, 445, 480, 496};
	(void)d; if (g) memcpy(g, t, sizeof t); return sizeof t / sizeof *t;
}
int rtlsdr_reset_buffer(rtlsdr_dev_t *d) { (void)d; return 0; }
int rtlsdr_cancel_async(rtlsdr_dev_t *d) { if (d) d->stop = 1; return 0; }

static uint32_t seed = 12345;
static inline double noise(void) { seed = seed * 1664525u + 1013904223u; return ((double)(seed >> 8) / 8388608.0) - 1.0; }
static void fill(rtlsdr_dev_t *d, uint8_t *b, uint32_t len) {
	uint32_t k; int s;
	if (d->testmode) { for (k = 0; k < len; k++) b[k] = d->cnt++; return; }
	for (s = 0; s < n_src; s++)
		if (src[s].iq && fabs(src[s].hz - d->freq) < 1000) {       /* valmiit näytteet sellaisenaan, kohina jo mukana */
			long p = (long)src[s].pos;
			for (k = 0; k < len; k++) { b[k] = src[s].iq[p]; if (++p >= src[s].n) p = 0; }
			src[s].pos = p; return;
		}
	for (k = 0; k + 1 < len; k += 2) {
		double i = noise() * noise_amp, q = noise() * noise_amp;
		for (s = 0; s < n_src; s++) {
			double off = src[s].hz - d->freq, a, x; long p;
			if (src[s].iq || fabs(off) > d->rate * 0.5) continue;
			p = (long)src[s].pos; x = src[s].pos - p;
			a = (src[s].a[p] * (1 - x) + src[s].a[(p + 1) % src[s].n] * x) / 32768.0;
			src[s].pos += 48000.0 / d->rate; if (src[s].pos >= src[s].n) src[s].pos -= src[s].n;
			if (src[s].kind == 'f') {                                    /* FM, deviaatio 3 kHz täydellä äänellä */
				src[s].phase += 2 * M_PI * (off + 3000.0 * a) / d->rate;
				i += 40 * cos(src[s].phase); q += 40 * sin(src[s].phase);
			} else {                                                      /* USB: ääni kaksikanavaisena analyyttisenä signaalina (Weaver) */
				static double li[MAXSRC][4], lq[MAXSRC][4]; int z; double w = src[s].carrier, ai, aq, c = 1 - exp(-2 * M_PI * 1500.0 / d->rate);
				src[s].carrier += 2 * M_PI * 1500.0 / d->rate; if (src[s].carrier > 2 * M_PI) src[s].carrier -= 2 * M_PI;
				ai = a * cos(w); aq = -a * sin(w);
				for (z = 0; z < 4; z++) { ai = li[s][z] += c * (ai - li[s][z]); aq = lq[s][z] += c * (aq - lq[s][z]); }
				src[s].phase += 2 * M_PI * (off + 1500.0) / d->rate;
				i += 60 * (ai * cos(src[s].phase) - aq * sin(src[s].phase)); q += 60 * (ai * sin(src[s].phase) + aq * cos(src[s].phase));
			}
			if (src[s].phase > 2 * M_PI) src[s].phase -= 2 * M_PI; if (src[s].phase < -2 * M_PI) src[s].phase += 2 * M_PI;
		}
		i += 127.5; q += 127.5;
		b[k] = i < 0 ? 0 : i > 255 ? 255 : (uint8_t)i; b[k + 1] = q < 0 ? 0 : q > 255 ? 255 : (uint8_t)q;
	}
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
int rtlsdr_read_async(rtlsdr_dev_t *d, rtlsdr_read_async_cb_t cb, void *ctx, uint32_t num, uint32_t len) {
	uint8_t *b; double t0 = now(), sent = 0; long n = 0;
	(void)num; if (!len) len = 262144;
	if (utc) {
		int s; double u;
#ifdef _WIN32
		FILETIME f; GetSystemTimeAsFileTime(&f); u = (((uint64_t)f.dwHighDateTime << 32 | f.dwLowDateTime) - 116444736000000000ULL) / 1e7;
#else
		struct timespec t; clock_gettime(CLOCK_REALTIME, &t); u = t.tv_sec + t.tv_nsec / 1e9;
#endif
		for (s = 0; s < n_src; s++) if (src[s].a) src[s].pos = fmod(u * 48000.0, (double)src[s].n);
	}
	b = malloc(len);
	while (!d->stop) {
		if (lose_after >= 0 && n >= lose_after) { fprintf(stderr, "cb transfer status: 5, canceling...\n"); break; }
		fill(d, b, len); cb(b, len, ctx); n++;
		sent += len / 2.0 / d->rate;
		if (!fast) nap(sent - (now() - t0));
	}
	free(b); return 0;
}
int rtlsdr_read_sync(rtlsdr_dev_t *d, void *b, int len, int *n) { fill(d, b, len); *n = len; return 0; }
