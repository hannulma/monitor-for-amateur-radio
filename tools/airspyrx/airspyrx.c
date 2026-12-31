/* airspyrx – Airspy R2:n ja Minin näytteet Monitor for Amateur Radio -ohjelman purkuohjelmille. MIT.
 *
 * libairspy antaa näytteet laitteen omilla nopeuksilla (R2: 10 ja 2,5 MS/s, Mini: 6 ja 3 MS/s). Purkuohjelmat odottavat muita:
 *   -o adsb   16-bittinen I/Q 2,4 MS/s     dump1090 --iformat SC16
 *   -o vdl2   16-bittinen I/Q 1,05 MS/s    dumpvdl2 --sample-format S16_LE
 *   -o acars  16-bittinen I/Q 2,4 MS/s     acarsdec format=S16
 *   -o ais    16-bittinen I/Q 288 kS/s     AIS-catcher -r CS16 (molemmat AIS-kanavat)
 *   -o iq     16-bittinen I/Q 1,2 MS/s     hfdec (kuuntelu ja vesiputous)
 *   -o fm     FM-ääni 24 kHz, 16-bittinen  Direwolf (sama taso kuin rtl_fm:llä)
 * Näytteet menevät vakiotulosteeseen, tila ja virheet virhetulosteeseen.
 *
 *   airspyrx --list                                      laitteet JSON-listana: sarjanumero ja libusb-virhe
 *   airspyrx -d <sarjanumero> -f <Hz> -o <muoto> [-g 0…21] [-r low|high] [-p ppm] [-b]
 *   airspyrx -d <sarjanumero> --test <s>                 lukee laitetta kummallakin nopeudella ja kertoo, katoaako näytteitä
 *
 * Laitteella ei voi lähettää. Syöttöjännite antenniin (bias-T) vain valitsimella -b, ja se kytketään pois lopetettaessa. */
#include "airspy.h"
#include "usblist.h"
#include <inttypes.h>
#include <math.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <windows.h>
#else
#include <unistd.h>
#endif

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define GAIN_MAX 21
#define SHIFT 250000              /* Hz: kapeat lajit kuunnellaan keskitaajuuden vierestä, jossa ei ole laitteen omaa häiriötä */

static volatile sig_atomic_t stop;
static void on_sig(int s) { (void)s; stop = 1; }
static double mono(void)
{
#ifdef _WIN32
	LARGE_INTEGER c, f; QueryPerformanceCounter(&c); QueryPerformanceFrequency(&f); return (double)c.QuadPart / f.QuadPart;
#else
	struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9;
#endif
}
static void nap_ms(int ms)
{
#ifdef _WIN32
	Sleep(ms);
#else
	usleep(ms * 1000);
#endif
}

/* ---------------------------------------------------------------- näytetaajuuden muunnos: monivaiheinen FIR suhteessa L/M */
typedef struct { int L, M, T, phase, have, cap; float *h, *bi, *bq; } resamp_t;

static double bessel0(double x) { double s = 1, t = 1; for (int k = 1; k < 40; k++) { t *= (x / 2 / k) * (x / 2 / k); s += t; } return s; }
static int gcd(int a, int b) { while (b) { int t = a % b; a = b; b = t; } return a; }

/* Päästökaista pass, estokaista stop (Hz), vaimennus noin 70 dB (Kaiser) */
static void rs_init(resamp_t *r, int in, int out, double pass, double stp)
{
	int g = gcd(in, out), n; double fc = (pass + stp) / 2, beta = 6.8, *w, sum = 0;
	memset(r, 0, sizeof *r);
	r->L = out / g; r->M = in / g;
	r->T = ((int)ceil(4.35 * in / (stp - pass)) + 7) & ~7;                 /* kahdeksalla jaollinen; aina pidempi kuin askel M/L */
	n = r->L * r->T; w = malloc(n * sizeof *w); r->h = malloc(n * sizeof(float));
	for (int i = 0; i < n; i++) {
		double x = i - (n - 1) / 2.0, t = x / ((double)in * r->L), u = 2.0 * i / (n - 1) - 1;
		w[i] = (fabs(x) < 1e-9 ? 2 * fc : sin(2 * M_PI * fc * t) / (M_PI * t)) * bessel0(beta * sqrt(fmax(0, 1 - u * u)));
		sum += w[i];
	}
	/* vaihe p: kertoimet h[p + kL], aikajärjestyksessä vanhin näyte ensin */
	for (int p = 0; p < r->L; p++) for (int k = 0; k < r->T; k++) r->h[p * r->T + k] = (float)(w[p + (r->T - 1 - k) * r->L] * r->L / sum);
	free(w);
	r->cap = r->T + 262144; r->bi = calloc(r->cap, sizeof(float)); r->bq = calloc(r->cap, sizeof(float)); r->have = r->T - 1;
}
/* n näytettä sisään (i, q erikseen), palauttaa ulos tulleiden määrän */
static int rs_run(resamp_t *r, const float *i, const float *q, int n, float *oi, float *oq)
{
	int out = 0, pos = 0, T = r->T;
	memcpy(r->bi + r->have, i, n * sizeof(float)); memcpy(r->bq + r->have, q, n * sizeof(float)); r->have += n;
	while (pos + T <= r->have) {
		const float *h = r->h + r->phase * T, *a = r->bi + pos, *b = r->bq + pos; float si[8] = {0}, sq[8] = {0}, x = 0, y = 0;
		for (int k = 0; k < T; k += 8) for (int z = 0; z < 8; z++) { si[z] += h[k + z] * a[k + z]; sq[z] += h[k + z] * b[k + z]; }
		for (int z = 0; z < 8; z++) { x += si[z]; y += sq[z]; }
		oi[out] = x; oq[out++] = y;
		r->phase += r->M; pos += r->phase / r->L; r->phase %= r->L;
	}
	r->have -= pos; memmove(r->bi, r->bi + pos, r->have * sizeof(float)); memmove(r->bq, r->bq + pos, r->have * sizeof(float));
	return out;
}

/* ---------------------------------------------------------------- tila */
enum { ADSB, VDL2, ACARS, AIS, IQ, FM, TEST };
static struct {
	struct airspy_device *dev; int out, rate, gain; bool agc, fail; double freq;
	resamp_t a, chan, aud; float *i, *q, *oi, *oq, *ci, *cq; int16_t *pcm; int nco, nco_n; float nc[64], ns[64];
	float pi, pq, dc;
	volatile uint64_t got, dropped; volatile double t_last; double t_first; int first;
	double pw; uint64_t clip, nblk;                                       /* tason mittaus puolen sekunnin jaksoissa */
	volatile float level; volatile int clip_ppm; volatile int want_gain; int quiet;
	double sum_pw; uint64_t sum_n, sum_clip;
} S;

static int16_t s16(float x) { x *= 32767.0f; return (int16_t)(x > 32767 ? 32767 : x < -32767 ? -32767 : lrintf(x)); }
static void put(const int16_t *b, int n) { if (n && (fwrite(b, 2, n, stdout) != (size_t)n || fflush(stdout))) { S.fail = true; stop = 1; } }

/* Vahvistus: laske heti, kun muunnin leikkaantuu, ja nosta vain, kun pitkään on hiljaista. Muutoksen tekee pääsäie. */
static void agc_step(void)
{
	double p = (double)S.clip / S.nblk, lv = 10 * log10(S.pw / S.nblk + 1e-12); int g = S.want_gain;
	S.level = (float)lv; S.clip_ppm = (int)(p * 1e6);
	S.sum_pw += S.pw; S.sum_n += S.nblk; S.sum_clip += S.clip;
	S.pw = 0; S.clip = 0; S.nblk = 0;
	if (!S.agc) return;
	if (p > 0.02) g -= 3; else if (p > 0.001) g -= 1;
	S.quiet = p < 1e-6 && lv < (S.out == ADSB ? -30 : -42) ? S.quiet + 1 : 0;
	if (S.quiet >= 10) { g++; S.quiet = 0; }                              /* viisi sekuntia hiljaista */
	S.want_gain = g < 0 ? 0 : g > GAIN_MAX ? GAIN_MAX : g;
}

static int on_block(airspy_transfer *t)
{
	const float *x = t->samples; int n = t->sample_count, m, k;
	if (stop) return -1;
	if (!S.got) { S.t_first = mono(); S.first = n; }
	S.got += n; S.dropped += t->dropped_samples; S.t_last = mono();
	for (k = 0; k < n; k++) {                                              /* kirjaston I/Q-taso on puolet: 1,0 = muuntimen täysi alue */
		float i = 2 * x[2 * k], q = 2 * x[2 * k + 1], p = i * i + q * q;
		S.i[k] = i; S.q[k] = q; S.pw += p; if (p > 0.72f) S.clip++;
	}
	S.nblk += n;
	if (S.nblk >= (uint64_t)S.rate / 2) agc_step();
	if (S.out == TEST) return 0;
	if (S.nco_n) for (k = 0; k < n; k++) {
		float c = S.nc[S.nco], s = S.ns[S.nco], i = S.i[k], q = S.q[k];
		S.i[k] = i * c + q * s; S.q[k] = q * c - i * s;
		if (++S.nco == S.nco_n) S.nco = 0;
	}
	m = rs_run(&S.a, S.i, S.q, n, S.oi, S.oq);
	if (S.out != FM) {
		for (k = 0; k < m; k++) { S.pcm[2 * k] = s16(S.oi[k]); S.pcm[2 * k + 1] = s16(S.oq[k]); }
		put(S.pcm, 2 * m); return S.fail ? -1 : 0;
	}
	m = rs_run(&S.chan, S.oi, S.oq, m, S.ci, S.cq);
	for (k = 0; k < m; k++) {                                              /* FM-ilmaisu: vaiheen muutos näytteestä toiseen */
		float i = S.ci[k], q = S.cq[k], d = atan2f(q * S.pi - i * S.pq, i * S.pi + q * S.pq);
		S.pi = i; S.pq = q;
		S.dc += 0.004f * (d - S.dc);                                   /* taajuusvirheen tasajännite pois (30 Hz) */
		S.oi[k] = (d - S.dc) * (float)(1.0 / M_PI); S.oq[k] = 0;       /* 48 kHz: π = 24 kHz */
	}
	m = rs_run(&S.aud, S.oi, S.oq, m, S.ci, S.cq);
	for (k = 0; k < m; k++) S.pcm[k] = s16(S.ci[k]);                      /* rtl_fm: 12 kHz:n poikkeama = 16384, tässä sama */
	put(S.pcm, m); return S.fail ? -1 : 0;
}

/* ---------------------------------------------------------------- laite */
static int say(const char *code, int r) { fprintf(stderr, "airspyrx error: %s (%s)\n", code, r ? airspy_error_name(r) : "-"); return 1; }

static int why(uint64_t sn)      /* avaus ei onnistunut: syy libusb:ltä */
{
	usbdev_t u[8]; int n = usb_list(u, 8, 1), e = 0, hit = 0;
	for (int k = 0; k < n; k++) if (u[k].serial == sn || !u[k].serial) { hit = 1; if (!e) e = u[k].err; }
	return say(!hit ? "nodev" : e == -3 ? "access" : e == -6 ? "busy" : e == -12 || e == -5 ? "driver" : "open", 0);
}
static int open_dev(uint64_t sn, uint32_t *rates, uint32_t *n)
{
	char v[128] = ""; uint32_t lo;
	int r = airspy_open_sn(&S.dev, sn);
	if (r != AIRSPY_SUCCESS) return why(sn);
	*n = 0; airspy_get_samplerates(S.dev, n, 0);
	if (*n > 8) *n = 8;
	if (!*n || airspy_get_samplerates(S.dev, rates, *n) != AIRSPY_SUCCESS) return say("rates", 0);
	lo = rates[0]; for (uint32_t k = 1; k < *n; k++) if (rates[k] < lo) lo = rates[k];
	airspy_version_string_read(S.dev, v, sizeof v - 1);
	fprintf(stderr, "Found Rafael Micro R820T2 tuner\nAirspy %s, serial %016" PRIX64 ", firmware %s\nsample rates", lo == 2500000 ? "R2" : lo == 3000000 ? "Mini" : "receiver", sn, v);
	for (uint32_t k = 0; k < *n; k++) fprintf(stderr, " %u", rates[k]);
	fprintf(stderr, "\n");
	return 0;
}
static uint32_t pick(const uint32_t *r, uint32_t n, bool high)
{
	uint32_t b = r[0];
	for (uint32_t k = 1; k < n; k++) if (high ? r[k] > b : r[k] < b) b = r[k];
	return b;
}
static int start(uint32_t rate, uint32_t hz, bool bias)
{
	int r;
	S.rate = rate; S.got = S.dropped = 0; S.t_last = mono(); S.t_first = 0; S.pw = S.sum_pw = 0; S.clip = S.sum_clip = S.nblk = S.sum_n = 0;
	if ((r = airspy_set_sample_type(S.dev, AIRSPY_SAMPLE_FLOAT32_IQ)) != AIRSPY_SUCCESS || (r = airspy_set_samplerate(S.dev, rate)) != AIRSPY_SUCCESS) return say("rate", r);
	airspy_set_packing(S.dev, rate > 5000000);                             /* täysi nopeus pakattuna: neljännes vähemmän USB-liikennettä */
	if ((r = airspy_set_rf_bias(S.dev, bias)) != AIRSPY_SUCCESS && bias) return say("bias", r);
	if ((r = airspy_set_linearity_gain(S.dev, (uint8_t)S.gain)) != AIRSPY_SUCCESS) return say("gain", r);
	if ((r = airspy_start_rx(S.dev, on_block, NULL)) != AIRSPY_SUCCESS) return say("start", r);
	if ((r = airspy_set_freq(S.dev, hz)) != AIRSPY_SUCCESS) return say("freq", r);
	return 0;
}
static void status(void)
{
	fprintf(stderr, "status: %d S/s, gain %d, level %.1f dBFS, clipped %.3f %%, dropped %" PRIu64 " of %" PRIu64 "\n", S.rate, S.gain, S.level, S.clip_ppm / 1e4, (uint64_t)S.dropped, (uint64_t)S.got);
}
static bool alive(void) { return airspy_is_streaming(S.dev) == AIRSPY_TRUE && mono() - S.t_last < 3; }
static void set_gain(void) { if (S.want_gain != S.gain) { S.gain = S.want_gain; airspy_set_linearity_gain(S.dev, (uint8_t)S.gain); } }

static int test(uint32_t *rates, uint32_t n, double secs, uint32_t hz)
{
	uint32_t lo = pick(rates, n, false), hi = pick(rates, n, true); int bad = 0;
	for (int k = 0; k < (hi == lo ? 1 : 2) && !bad && !stop; k++) {
		uint32_t rate = k ? hi : lo; double t0, el;
		if (start(rate, hz, false)) return 1;
		for (t0 = mono(); mono() - t0 < secs + 0.5 && !stop;) { nap_ms(50); set_gain(); if (!alive()) { bad = say("lost", 0); break; } }
		el = S.t_last - S.t_first;                                         /* ensimmäinen pala on jo mukana laskussa */
		airspy_stop_rx(S.dev);
		fprintf(stderr, "test %u S/s: received %.1f %% in %.1f s, dropped %.3f %%, gain %d, level %.1f dBFS, clipped %.3f %%\n", rate, el > 0 ? 100.0 * (S.got - S.first) / (rate * el) : 0.0, el,
			S.got ? 100.0 * S.dropped / (S.got + S.dropped) : 100.0, S.gain, 10 * log10(S.sum_pw / (S.sum_n + 1e-9) + 1e-12), 100.0 * S.sum_clip / (S.sum_n + 1e-9));
	}
	return bad;
}

int main(int argc, char **argv)
{
	uint64_t sn = 0; double hz = 0, ppm = 0, tsecs = 0; bool bias = false, high = false; const char *o = NULL; uint32_t rates[8], n = 0; int g = -1, r, cap;
#ifdef _WIN32
	_setmode(_fileno(stdout), _O_BINARY);
#else
	signal(SIGPIPE, SIG_IGN); signal(SIGHUP, on_sig);
#endif
	signal(SIGTERM, on_sig); signal(SIGINT, on_sig);
	setvbuf(stderr, NULL, _IONBF, 0);
	for (int i = 1; i < argc; i++) {
		const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : "";
		if (!strcmp(a, "--list")) {
			usbdev_t u[8]; int k = usb_list(u, 8, 0);
			printf("["); for (int j = 0; j < k; j++) printf("%s{\"serial\":\"%0*" PRIX64 "\",\"err\":%d}", j ? "," : "", u[j].serial ? 16 : 1, u[j].serial, u[j].err);
			printf("]\n"); return 0;
		}
		else if (!strcmp(a, "-b")) bias = true;
		else if (!strcmp(a, "-d")) { sn = strtoull(v, NULL, 16); i++; }
		else if (!strcmp(a, "-f")) { hz = atof(v); i++; }
		else if (!strcmp(a, "-o")) { o = v; i++; }
		else if (!strcmp(a, "-g")) { g = atoi(v); i++; }
		else if (!strcmp(a, "-p")) { ppm = atof(v); i++; }
		else if (!strcmp(a, "-r")) { high = !strcmp(v, "high"); i++; }
		else if (!strcmp(a, "--test")) { tsecs = atof(v); i++; }
		else { fprintf(stderr, "airspyrx: %s?\n", a); return 2; }
	}
	S.out = tsecs > 0 ? TEST : !o ? -1 : !strcmp(o, "adsb") ? ADSB : !strcmp(o, "vdl2") ? VDL2 : !strcmp(o, "acars") ? ACARS : !strcmp(o, "ais") ? AIS : !strcmp(o, "iq") ? IQ : !strcmp(o, "fm") ? FM : -1;
	if (S.out < 0 || !sn || (S.out != TEST && (hz < 24e6 || hz > 1.8e9))) { fprintf(stderr, "airspyrx --list | -d serial -f Hz -o adsb|vdl2|acars|ais|iq|fm [-g 0..21] [-r low|high] [-p ppm] [-b] | -d serial --test s\n"); return 2; }
	cap = 262144;                                                          /* libairspyn suurin pala: 256 kt = 65536–87381 I/Q-näytettä */
	S.i = malloc(cap * 4); S.q = malloc(cap * 4); S.oi = malloc(cap * 4); S.oq = malloc(cap * 4); S.ci = malloc(cap * 4); S.cq = malloc(cap * 4); S.pcm = malloc(cap * 4);
	S.agc = g < 0; S.gain = S.want_gain = g >= 0 ? (g > GAIN_MAX ? GAIN_MAX : g) : S.out == ADSB ? GAIN_MAX : 14;
	if ((r = open_dev(sn, rates, &n))) return r;
	if (S.out == TEST) { r = test(rates, n, tsecs, hz >= 24e6 ? (uint32_t)hz : 144800000); airspy_close(S.dev); return r; }

	uint32_t rate = pick(rates, n, high); double wide = rate > 5000000 ? 1 : 0, shift = S.out == ADSB || S.out == VDL2 || S.out == ACARS || S.out == AIS ? 0 : SHIFT;
	if (S.out == ADSB || S.out == ACARS) rs_init(&S.a, rate, 2400000, wide ? 1000e3 : 1100e3, wide ? 1400e3 : 1300e3);
	else if (S.out == VDL2) rs_init(&S.a, rate, 1050000, 200e3, 800e3);
	else if (S.out == AIS) rs_init(&S.a, rate, 288000, 45e3, 200e3);
	else if (S.out == IQ) rs_init(&S.a, rate, 1200000, 500e3, 690e3);
	else rs_init(&S.a, rate, 48000, 11e3, 37e3);
	if (S.out == FM) { rs_init(&S.chan, 48000, 48000, 7500, 11500); rs_init(&S.aud, 48000, 24000, 5000, 12000); }
	if (shift) { S.nco_n = rate / SHIFT; for (int k = 0; k < S.nco_n; k++) { S.nc[k] = (float)cos(2 * M_PI * k / S.nco_n); S.ns[k] = (float)sin(2 * M_PI * k / S.nco_n); } }
	r = start(rate, (uint32_t)llround((hz - shift) * (1 + ppm / 1e6)), bias);
	double t0 = mono(), next = 3;
	while (!r && !stop) {
		nap_ms(100); set_gain();
		if (!alive() && !stop) { r = say("lost", 0); break; }
		if (mono() - t0 > next) { status(); next += next < 10 ? 57 : 600; }
	}
	airspy_stop_rx(S.dev);
	if (bias) airspy_set_rf_bias(S.dev, 0);
	airspy_close(S.dev);
	return r;
}
