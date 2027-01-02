/* hfdec – kuuntelu SDR-tikulla: Monitor for Amateur Radion oma apuohjelma (MIT, kuten itse ohjelma).
 *
 * Lukee tikun I/Q-näytteet leveänä kaistana (1,2 tai 2,4 MS/s) standardisyötteestä, poimii siitä yhden kanavan, ilmaisee puheen (USB, LSB, AM, FM), CW:n
 * tai digilähetteen, purkaa FT8:n ja FT4:n (ft8_lib, MIT), laskee vesiputousnäytön rivit (KISS FFT, BSD) ja soittaa äänen haluttaessa
 * äänilaitteeseen, josta esim. WSJT-X lukee sen (miniaudio, public domain). Ei lähetä mitään eikä avaa verkkoyhteyksiä.
 *
 *   hfdec --rate <näytteitä/s, 48000:n kerrannainen> --fmt u8|s16 --ctl <tiedosto> [--play <laitteen nimen osa>] [--t0 <unix-aika>] [--pkt <Hz>,<Hz>]…
 *   hfdec --list                      äänilähdöt JSON-listana
 *
 * --pkt <etäisyys keskitaajuudesta>,<kaistan puolikas>: pakettikanava (enintään neljä). Se ilmaistaan samasta kaistasta koko ajan kuunneltavasta
 * kanavasta riippumatta, ja ääni menee 24 kHz:n näytteinä pakettien purkuohjelmalle (Direwolf).
 *
 * Ohjaus: tiedostossa on yksi rivi "HR1 <nro> <näytön taajuus Hz> <kanavan etäisyys keskitaajuudesta Hz> <laji> <ft8|ft4|-> <kohinasalpa 0–9> <W|N|WN|-> <nro>".
 * Se luetaan 40 ms:n välein, joten taajuus ja laji vaihtuvat ilman uudelleenkäynnistystä. Sama numero alussa ja lopussa = rivi on kokonaan kirjoitettu.
 *
 * Tuloste: kehyksiä [tyyppi 1 tavu][pituus 2 tavua, LE][sisältö]
 *   A  ääni, 12 kHz, 16-bittinen mono
 *   P  pakettikanavan ääni: kanavan numero (1 tavu) ja 24 kHz:n 16-bittinen mono
 *   W  vesiputouksen rivi koko kaistasta, N  rivi kanavan ympäriltä (48 kHz): int32 keskikohdan etäisyys (Hz), float32 yhden pisteen leveys (Hz),
 *      sitten piste tavua kohti: taso dBFS = (arvo − 255) / 2
 *   J  JSON: {"lvl": dBFS, "sq": 0|1} puolen sekunnin välein ja kun kohinasalpa vaihtuu, {"dec": [{"snr","dt","hz","msg"}…], "t": jakson alku,
 *      "m": "FT8"|"FT4", "f": näytön taajuus}, {"play": nimi}, {"err": teksti},
 *      {"load": laskentaan kulunut osuus yhdestä ytimestä (%), "lost": näytteistä puuttuneet sekunnit} kymmenen sekunnin välein
 */
#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <windows.h>
#include <shellapi.h>
#endif

#define MA_NO_ENCODING
#define MA_NO_DECODING
#define MA_NO_GENERATION
#define MA_NO_ENGINE
#define MA_NO_NULL
#define MA_NO_NODE_GRAPH
#define MA_NO_RESOURCE_MANAGER
#define MINIAUDIO_IMPLEMENTATION
#include "miniaudio.h"

#include <common/monitor.h>
#include <fft/kiss_fft.h>
#include <ft8/decode.h>
#include <ft8/encode.h>
#include <ft8/message.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define IQ_RATE 48000
#define AF_RATE 12000
#define DECIM (IQ_RATE / AF_RATE)
#define CHUNK 1920                       /* 40 ms kanavan näytteitä kerrallaan */

static pthread_mutex_t out_lock = PTHREAD_MUTEX_INITIALIZER;

static void frame_out(char type, const void *data, size_t n)
{
	uint8_t h[3] = { (uint8_t)type, (uint8_t)(n & 255), (uint8_t)(n >> 8) };
	if (n > 65535)
		return;
	pthread_mutex_lock(&out_lock);
	if (fwrite(h, 1, 3, stdout) != 3 || (n && fwrite(data, 1, n, stdout) != n) || fflush(stdout))
		_Exit(0);                        /* lukija sulkeutui */
	pthread_mutex_unlock(&out_lock);
}
static void json_out(const char *s) { frame_out('J', s, strlen(s)); }

static double now_s(void)
{
#ifdef _WIN32
	FILETIME f;
	GetSystemTimePreciseAsFileTime(&f);
	return (((uint64_t)f.dwHighDateTime << 32 | f.dwLowDateTime) - 116444736000000000ULL) / 1e7;
#else
	struct timespec t;
	clock_gettime(CLOCK_REALTIME, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
#endif
}

static double cpu_s(void)                       /* tämän ohjelman käyttämä suoritinaika */
{
#ifdef _WIN32
	FILETIME a, b, k, u;
	if (!GetProcessTimes(GetCurrentProcess(), &a, &b, &k, &u)) return 0;
	return ((double)((uint64_t)k.dwHighDateTime << 32 | k.dwLowDateTime) + (double)((uint64_t)u.dwHighDateTime << 32 | u.dwLowDateTime)) / 1e7;
#else
	struct timespec t;
	clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
#endif
}

static size_t esc(char *d, size_t cap, const char *s)      /* JSON-merkkijonon sisältö */
{
	size_t n = 0;
	for (; *s && n + 7 < cap; s++) {
		unsigned char c = (unsigned char)*s;
		if (c == '"' || c == '\\') { d[n++] = '\\'; d[n++] = (char)c; }
		else if (c < 32) n += (size_t)snprintf(d + n, cap - n, "\\u%04x", c);
		else d[n++] = (char)c;
	}
	d[n] = 0;
	return n;
}

/* ---------------------------------------------------------------- suodattimet
 * Neljän luvun vektorit kirjoitetaan auki: kääntäjän oma vektorointi tekee näistä silmukoista noin neljä kertaa hitaampia. */
typedef float v4 __attribute__((vector_size(16), aligned(4), may_alias));
#define V(p) (*(const v4 *)(p))
#define SUM(v) ((v)[0] + (v)[1] + (v)[2] + (v)[3])
/* kompleksisten näytteiden ja reaalisten kertoimien tulo */
static inline void dot(const float *h, const float *a, const float *b, int n, float *re, float *im)
{
	v4 x = {0}, y = {0}, x2 = {0}, y2 = {0}; int k = 0;
	for (; k + 8 <= n; k += 8) { v4 c = V(h + k), d = V(h + k + 4); x += c * V(a + k); y += c * V(b + k); x2 += d * V(a + k + 4); y2 += d * V(b + k + 4); }
	x += x2; y += y2;
	float r = SUM(x), i = SUM(y);
	for (; k < n; k++) { r += h[k] * a[k]; i += h[k] * b[k]; }
	*re = r; *im = i;
}
typedef struct { int n, pos; float *h, *re, *im; } fir_t;

static void fir_init(fir_t *f, int n, double cut)          /* ikkunoitu sinc (Blackman), cut = rajataajuus / näytetaajuus */
{
	double sum = 0;
	free(f->h); free(f->re); free(f->im);          /* laji vaihtui: uudet kertoimet */
	f->n = n; f->pos = 0;
	f->h = calloc((size_t)n, sizeof(float)); f->re = calloc((size_t)n * 2, sizeof(float)); f->im = calloc((size_t)n * 2, sizeof(float));
	for (int i = 0; i < n; i++) {
		double t = i - (n - 1) / 2.0, w = 0.42 - 0.5 * cos(2 * M_PI * i / (n - 1)) + 0.08 * cos(4 * M_PI * i / (n - 1));
		double v = (fabs(t) < 1e-9 ? 2 * cut : sin(2 * M_PI * cut * t) / (M_PI * t)) * w;
		f->h[i] = (float)v; sum += v;
	}
	for (int i = 0; i < n; i++) f->h[i] = (float)(f->h[i] / sum);
}
static inline void fir_push(fir_t *f, float re, float im)  /* kaksoispuskuri: laskenta ilman kiertoa */
{
	f->re[f->pos] = f->re[f->pos + f->n] = re;
	f->im[f->pos] = f->im[f->pos + f->n] = im;
	if (++f->pos == f->n) f->pos = 0;
}
static inline void fir_get(const fir_t *f, float *re, float *im)
{
	dot(f->h, f->re + f->pos, f->im + f->pos, f->n, re, im);
}

/* Näytetaajuuden jako kokonaisluvulla D (Kaiser, noin 80 dB). Lohkoittain: historia ja uudet näytteet peräkkäin. */
typedef struct { int n, D; float *h, *re, *im; } dec_t;

static double bessel0(double x) { double s = 1, t = 1; for (int k = 1; k < 40; k++) { t *= (x / 2 / k) * (x / 2 / k); s += t; } return s; }
static void dec_init(dec_t *d, double rate, int D, double pass, double stop, int block)
{
	double fc = (pass + stop) / 2 / rate, sum = 0;
	d->D = D; d->n = ((int)ceil(5.0 * rate / (stop - pass)) + 7) & ~7;
	d->h = calloc((size_t)d->n, sizeof(float)); d->re = calloc((size_t)(d->n + block), sizeof(float)); d->im = calloc((size_t)(d->n + block), sizeof(float));
	for (int i = 0; i < d->n; i++) {
		double t = i - (d->n - 1) / 2.0, u = 2.0 * i / (d->n - 1) - 1, v = (fabs(t) < 1e-9 ? 2 * fc : sin(2 * M_PI * fc * t) / (M_PI * t)) * bessel0(7.86 * sqrt(fmax(0, 1 - u * u)));
		d->h[i] = (float)v; sum += v;
	}
	for (int i = 0; i < d->n; i++) d->h[i] = (float)(d->h[i] / sum);
}
/* uudet n näytettä ovat jo kohdassa re + n_taps, im + n_taps */
static int dec_run(dec_t *d, int n, float *oi, float *oq)
{
	int m = 0;
	for (int p = d->D; p <= n; p += d->D, m++) dot(d->h, d->re + p, d->im + p, d->n, oi + m, oq + m);
	memmove(d->re, d->re + n, (size_t)d->n * sizeof(float)); memmove(d->im, d->im + n, (size_t)d->n * sizeof(float));
	return m;
}

/* Koko kaistan näytteet: historia ja uusi lohko peräkkäin, yhteinen kaikille kanaville. */
static struct { int rate, D1, n, len; float *h, *re, *im; } wide;
static void wide_init(int rate, int D1, int block)
{
	dec_t d; double r1 = (double)rate / D1;
	dec_init(&d, rate, D1, 22e3, r1 - 24e3, 0);
	wide.rate = rate; wide.D1 = D1; wide.n = d.n; wide.len = block; wide.h = d.h; free(d.re); free(d.im);
	wide.re = calloc((size_t)(d.n + block), sizeof(float)); wide.im = calloc((size_t)(d.n + block), sizeof(float));
}
static void wide_next(void)                      /* lohko käsitelty: sen loppu jää historiaksi */
{
	memmove(wide.re, wide.re + wide.len, (size_t)wide.n * sizeof(float)); memmove(wide.im, wide.im + wide.len, (size_t)wide.n * sizeof(float));
}

/* Kanava koko kaistasta. Suodattimen kertoimet siirretään kanavan kohdalle, jolloin riittää kiertää harvennettuja näytteitä eikä koko kaistaa:
 * toinen ja kolmas kanava maksavat vain muutaman prosentin yhdestä ytimestä. */
typedef struct { float *hr, *hi; double off, nr, ni; } mix_t;
static void mix_set(mix_t *m, double off)        /* vaihe jatkuu, joten taajuutta voi siirtää kesken kuuntelun */
{
	double w = -2 * M_PI * off / wide.rate;
	if (!m->hr) { m->hr = calloc((size_t)wide.n, sizeof(float)); m->hi = calloc((size_t)wide.n, sizeof(float)); m->nr = 1; m->ni = 0; }
	m->off = off;
	for (int i = 0; i < wide.n; i++) { double a = w * (i - (wide.n - 1) / 2.0); m->hr[i] = (float)(wide.h[i] * cos(a)); m->hi[i] = (float)(wide.h[i] * sin(a)); }
}
static int mix_run(mix_t *m, float *oi, float *oq)
{
	int k = 0; double w = -2 * M_PI * m->off / wide.rate * wide.D1, cr = cos(w), sr = sin(w);
	for (int p = wide.D1; p <= wide.len; p += wide.D1) {
		const float *a = wide.re + p, *b = wide.im + p; v4 x = {0}, y = {0}, x2 = {0}, y2 = {0};
		for (int j = 0; j < wide.n; j += 8) {
			v4 c = V(m->hr + j), s = V(m->hi + j), c2 = V(m->hr + j + 4), s2 = V(m->hi + j + 4), u = V(a + j), v = V(b + j), u2 = V(a + j + 4), v2 = V(b + j + 4);
			x += c * u - s * v; y += c * v + s * u; x2 += c2 * u2 - s2 * v2; y2 += c2 * v2 + s2 * u2;
		}
		x += x2; y += y2;
		float r = SUM(x), i = SUM(y);
		double q = m->nr * cr - m->ni * sr; m->ni = m->nr * sr + m->ni * cr; m->nr = q;
		oi[k] = (float)(r * m->nr - i * m->ni); oq[k++] = (float)(r * m->ni + i * m->nr);
	}
	double len = 1 / sqrt(m->nr * m->nr + m->ni * m->ni); m->nr *= len; m->ni *= len;      /* pituus korjataan lohkon välein */
	return k;
}

/* ---------------------------------------------------------------- vesiputous */
#define FFT_N 4096
typedef struct { kiss_fft_cfg cfg; float win[FFT_N], pw[FFT_N]; int cnt; char type; double bin; } spec_t;
static void spec_init(spec_t *s, char type, double rate)
{
	double sum = 0;
	s->cfg = kiss_fft_alloc(FFT_N, 0, NULL, NULL); s->type = type; s->bin = rate / FFT_N; s->cnt = 0;
	memset(s->pw, 0, sizeof s->pw);
	for (int i = 0; i < FFT_N; i++) sum += s->win[i] = (float)(0.5 - 0.5 * cos(2 * M_PI * i / FFT_N));
	for (int i = 0; i < FFT_N; i++) s->win[i] = (float)(s->win[i] / sum);      /* täysi alue = 0 dB */
}
static void spec_add(spec_t *s, const float *re, const float *im)
{
	static kiss_fft_cpx in[FFT_N], out[FFT_N];
	for (int i = 0; i < FFT_N; i++) { in[i].r = re[i] * s->win[i]; in[i].i = im[i] * s->win[i]; }
	kiss_fft(s->cfg, in, out);
	for (int i = 0; i < FFT_N; i++) s->pw[i] += out[i].r * out[i].r + out[i].i * out[i].i;
	s->cnt++;
}
static void spec_out(spec_t *s, int32_t off)
{
	static uint8_t b[8 + FFT_N]; float bin = (float)s->bin;
	if (!s->cnt) return;
	memcpy(b, &off, 4); memcpy(b + 4, &bin, 4);
	for (int i = 0; i < FFT_N; i++) {              /* pienin taajuus ensin */
		float db = 10 * log10f(s->pw[(i + FFT_N / 2) % FFT_N] / s->cnt + 1e-14f), v = 255 + 2 * db;
		b[8 + i] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v + 0.5f);
	}
	frame_out(s->type, b, sizeof b);
	memset(s->pw, 0, sizeof s->pw); s->cnt = 0;
}

/* ---------------------------------------------------------------- FT8 / FT4 */
#define MAX_DEC 100
#define HASHES 1024
static struct { char call[12]; uint32_t hash; uint32_t age; } calls[HASHES];
static uint32_t call_clock;

static bool hash_get(ftx_callsign_hash_type_t type, uint32_t hash, char *call)
{
	int sh = type == FTX_CALLSIGN_HASH_10_BITS ? 12 : type == FTX_CALLSIGN_HASH_12_BITS ? 10 : 0;
	uint32_t best = 0; int hit = -1;
	for (int i = 0; i < HASHES; i++)
		if (calls[i].call[0] && (calls[i].hash >> sh) == hash && calls[i].age >= best) { best = calls[i].age; hit = i; }
	call[0] = 0;
	if (hit >= 0) strcpy(call, calls[hit].call);
	return hit >= 0;
}
static void hash_put(const char *call, uint32_t hash)
{
	int at = 0;
	for (int i = 0; i < HASHES; i++) {
		if (calls[i].call[0] && calls[i].hash == hash && !strcmp(calls[i].call, call)) { calls[i].age = ++call_clock; return; }
		if (!calls[i].call[0]) { at = i; break; }
		if (calls[i].age < calls[at].age) at = i;
	}
	snprintf(calls[at].call, sizeof calls[at].call, "%s", call);
	calls[at].hash = hash & 0x3FFFFF; calls[at].age = ++call_clock;
}
static ftx_callsign_hash_interface_t hash_if = { hash_get, hash_put };

static int cmp_u8(const void *a, const void *b) { return *(const uint8_t *)a - *(const uint8_t *)b; }

/* Signaali-kohinasuhde 2500 Hz:n kaistassa: lähetetyt sävelet tiedetään puretusta viestistä, kohina on koko kuvan mediaani. */
static float snr_of(const ftx_waterfall_t *wf, const ftx_candidate_t *c, const ftx_message_t *m, float noise_db)
{
	uint8_t tones[FT4_NN > FT8_NN ? FT4_NN : FT8_NN];
	int ft4 = wf->protocol == FTX_PROTOCOL_FT4, n = ft4 ? FT4_NN : FT8_NN, cnt = 0;
	double sum = 0, noise = pow(10, noise_db / 10);
	if (ft4) ft4_encode(m->payload, tones); else ft8_encode(m->payload, tones);
	for (int s = 0; s < n; s++) {
		int b = c->time_offset + s;
		if (b < 0 || b >= wf->num_blocks || c->freq_offset + tones[s] >= wf->num_bins) continue;
		size_t o = ((size_t)b * wf->time_osr + c->time_sub) * wf->freq_osr + c->freq_sub;
		sum += pow(10, WF_ELEM_MAG(wf->mag[o * wf->num_bins + c->freq_offset + tones[s]]) / 10);
		cnt++;
	}
	if (!cnt) return -30;
	double sig = sum / cnt - noise, bin = (ft4 ? 20.833 : 6.25) * 1.5;      /* Hann-ikkunan kohinakaista 1,5 × binin leveys */
	if (sig < noise * 0.05) sig = noise * 0.05;
	return (float)(10 * log10(sig / noise) - 10 * log10(2500 / bin) - 7);      /* −7 dB: verrattu WSJT-X:n raportteihin 200 viestillä */
}

typedef struct { float *a; int n; double t0; long dial; bool ft4; } job_t;
static job_t job; static bool job_ready; static bool ft4; static long dial;
static pthread_mutex_t job_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t job_cond = PTHREAD_COND_INITIALIZER;

static void decode_slot(const job_t *j)
{
	monitor_t mon; const bool ft4 = j->ft4;
	monitor_config_t cfg = { .f_min = 100, .f_max = 3100, .sample_rate = AF_RATE, .time_osr = 2, .freq_osr = 2, .protocol = ft4 ? FTX_PROTOCOL_FT4 : FTX_PROTOCOL_FT8 };
	static char js[60000];
	ftx_candidate_t cand[200];
	ftx_message_t seen[MAX_DEC];
	int nd = 0;
	size_t p;
	/* tasolle, joka mahtuu ft8_libin 0…−120 dB:n asteikkoon */
	float pk = 1e-9f;
	for (int i = 0; i < j->n; i++) if (fabsf(j->a[i]) > pk) pk = fabsf(j->a[i]);
	for (int i = 0; i < j->n; i++) j->a[i] /= pk;
	monitor_init(&mon, &cfg);
	for (int i = 0; i + mon.block_size <= j->n; i += mon.block_size) monitor_process(&mon, j->a + i);
	size_t tot = (size_t)mon.wf.num_blocks * mon.wf.block_stride, step = tot / 20000 + 1, k = 0;
	uint8_t *smp = malloc(tot / step + 2);
	for (size_t i = 0; i < tot; i += step) smp[k++] = mon.wf.mag[i];
	qsort(smp, k, 1, cmp_u8);
	/* mediaani → keskiteho: kohinan teho on eksponenttijakautunut, mediaani = keskiarvo · ln 2 */
	float noise = k ? WF_ELEM_MAG(smp[k / 2]) + 1.59f : -100;
	free(smp);
	int nc = ftx_find_candidates(&mon.wf, 200, cand, 10);
	p = (size_t)snprintf(js, sizeof js, "{\"t\":%.0f,\"m\":\"%s\",\"f\":%ld,\"dec\":[", j->t0, ft4 ? "FT4" : "FT8", j->dial);
	for (int i = 0; i < nc && nd < MAX_DEC; i++) {
		ftx_message_t m; ftx_decode_status_t st; bool dup = false;
		if (!ftx_decode_candidate(&mon.wf, &cand[i], 25, &m, &st)) continue;
		for (int d = 0; d < nd; d++) if (seen[d].hash == m.hash && !memcmp(seen[d].payload, m.payload, sizeof m.payload)) dup = true;
		if (dup) continue;
		seen[nd++] = m;
		char txt[FTX_MAX_MESSAGE_LENGTH + 8], e[200]; ftx_message_offsets_t off;
		if (ftx_message_decode(&m, &hash_if, txt, &off) != FTX_MESSAGE_RC_OK) continue;
		esc(e, sizeof e, txt);
		float hz = (mon.min_bin + cand[i].freq_offset + (float)cand[i].freq_sub / mon.wf.freq_osr) / mon.symbol_period;
		float dt = (cand[i].time_offset + (float)cand[i].time_sub / mon.wf.time_osr) * mon.symbol_period - (ft4 ? 0.6f : 0.68f);      /* kuten WSJT-X */
		if (p + 300 > sizeof js) break;
		p += (size_t)snprintf(js + p, sizeof js - p, "%s{\"snr\":%.0f,\"dt\":%.1f,\"hz\":%.0f,\"msg\":\"%s\"}", js[p - 1] == '[' ? "" : ",", snr_of(&mon.wf, &cand[i], &m, noise), dt, hz, e);
	}
	snprintf(js + p, sizeof js - p, "]}");
	json_out(js);
	monitor_free(&mon);
}
static void *decoder(void *arg)
{
	(void)arg;
	for (;;) {
		pthread_mutex_lock(&job_lock);
		while (!job_ready) pthread_cond_wait(&job_cond, &job_lock);
		job_t j = job; job_ready = false;
		pthread_mutex_unlock(&job_lock);
		decode_slot(&j);
		free(j.a);
	}
	return NULL;
}
static float *slot; static int slot_n, slot_len; static double slot_t0 = -1, slot_per;
static void slot_done(void)
{
	job_t j = { malloc((size_t)slot_len * sizeof(float)), slot_len, slot_t0, dial, ft4 };
	if (!j.a) return;
	memcpy(j.a, slot, (size_t)slot_len * sizeof(float));
	pthread_mutex_lock(&job_lock);
	if (job_ready) free(job.a);                /* edellinen jäi purkamatta: uusin voittaa */
	job = j; job_ready = true;
	pthread_cond_signal(&job_cond);
	pthread_mutex_unlock(&job_lock);
}
static void slot_feed(const float *a, int n, double t)     /* t = ensimmäisen näytteen aika */
{
	for (int i = 0; i < n; i++) {
		double ti = t + (double)i / AF_RATE, s0 = floor(ti / slot_per) * slot_per;
		if (s0 != slot_t0) {
			if (slot_t0 >= 0 && slot_n > slot_len * 3 / 4 && slot_n < slot_len) slot_done();      /* lyhyeksi jäänyt jakso */
			slot_t0 = s0; memset(slot, 0, (size_t)slot_len * sizeof(float));
			slot_n = (int)((ti - s0) * AF_RATE);
		} else if (i == 0 && abs((int)((ti - s0) * AF_RATE) - slot_n) > AF_RATE / 5)
			slot_n = (int)((ti - s0) * AF_RATE);        /* näytteitä katosi: kohdistetaan kelloon */
		if (slot_n < slot_len) {
			slot[slot_n++] = a[i];
			if (slot_n == slot_len) slot_done();
		}
	}
}

/* ---------------------------------------------------------------- äänilaite */
#define RING (AF_RATE * 2)
static float ring[RING]; static volatile uint32_t ring_w, ring_r; static bool ring_run;
static void on_play(ma_device *d, void *out, const void *in, ma_uint32 n)
{
	float *o = out; (void)d; (void)in;
	uint32_t have = ring_w - ring_r;
	if (!ring_run && have >= AF_RATE / 5) ring_run = true;      /* 200 ms puskuria ennen aloitusta */
	if (have > (ring_run ? AF_RATE * 6 / 10 : AF_RATE / 5)) ring_r = ring_w - AF_RATE / 5;      /* viivettä kertynyt: WSJT-X näyttäisi sen DT-arvona */
	for (ma_uint32 i = 0; i < n; i++) {
		if (ring_run && ring_w != ring_r) { o[i] = ring[ring_r % RING]; ring_r++; }
		else { o[i] = 0; ring_run = false; }
	}
}
static void ring_put(float v)
{
	if (ring_w - ring_r >= AF_RATE) return;             /* äänilaitteen kello käy hitaammin: jätetään väliin */
	ring[ring_w % RING] = v; ring_w++;
}
static int devices(ma_context *ctx, ma_device_info **p, ma_uint32 *n)
{
	if (ma_context_init(NULL, 0, NULL, ctx) != MA_SUCCESS) return -1;
	return ma_context_get_devices(ctx, p, n, NULL, NULL) == MA_SUCCESS ? 0 : -1;
}
static int list_devices(void)
{
	ma_context ctx; ma_device_info *p; ma_uint32 n; char e[600];
	printf("[");
	if (!devices(&ctx, &p, &n))
		for (ma_uint32 i = 0, k = 0; i < n; i++) {
			if (!strncmp(p[i].name, "Discard all samples", 19)) continue;       /* ALSAn null-laite */
			esc(e, sizeof e, p[i].name);
			printf("%s{\"name\":\"%s\",\"def\":%s}", k++ ? "," : "", e, p[i].isDefault ? "true" : "false");
		}
	printf("]\n");
	return 0;
}
static bool play_open(const char *want)
{
	static ma_context ctx; static ma_device dev; ma_device_info *p; ma_uint32 n; int hit = -1; char e[600], js[700];
	if (devices(&ctx, &p, &n)) { json_out("{\"err\":\"noaudio\"}"); return false; }
	for (ma_uint32 i = 0; i < n && hit < 0; i++) if (!strcmp(p[i].name, want)) hit = (int)i;
	for (ma_uint32 i = 0; i < n && hit < 0; i++) if (strstr(p[i].name, want)) hit = (int)i;
	if (hit < 0) { json_out("{\"err\":\"nodev\"}"); return false; }
	ma_device_config c = ma_device_config_init(ma_device_type_playback);
	c.playback.pDeviceID = &p[hit].id; c.playback.format = ma_format_f32; c.playback.channels = 1; c.sampleRate = AF_RATE; c.dataCallback = on_play;
	c.periodSizeInMilliseconds = 40;
	if (ma_device_init(&ctx, &c, &dev) != MA_SUCCESS || ma_device_start(&dev) != MA_SUCCESS) { json_out("{\"err\":\"devopen\"}"); return false; }
	esc(e, sizeof e, p[hit].name);
	snprintf(js, sizeof js, "{\"play\":\"%s\"}", e);
	json_out(js);
	return true;
}

/* Ensimmäisen näytteen kellonaika. Näytteet tulevat ryöppyinä ja kuormitettu kone viivästää niitä, muttei koskaan aikaista:
 * aikaisin saapuminen viiden sekunnin ikkunassa kertoo oikean ajan. Kadonneet näytteet korjautuvat seuraavassa ikkunassa. */
static int rate = IQ_RATE; static double lost;
static double clock_est(uint64_t have)
{
	static double est, win; static uint64_t next;
	double off = now_s() - (double)have / rate;
	if (!next) { est = win = off; next = have + 5 * (uint64_t)rate; }
	if (off < win) win = off;
	if (win < est) est = win;
	if (have >= next) { if (have > 15 * (uint64_t)rate && win - est > 0.05) lost += win - est; est = win; win = off; next = have + 5 * (uint64_t)rate; }
	return est;
}

/* ---------------------------------------------------------------- FM */
typedef struct { double b0, b1, b2, a1, a2, x1, x2, y1, y2; } biq_t;
static void biq_init(biq_t *f, char type, double fs, double hz, double q)       /* h = ylipäästö, b = kaistanpäästö (RBJ) */
{
	double w = 2 * M_PI * hz / fs, c = cos(w), al = sin(w) / (2 * q), a0 = 1 + al;
	memset(f, 0, sizeof *f);
	if (type == 'h') { f->b0 = (1 + c) / 2 / a0; f->b1 = -(1 + c) / a0; f->b2 = f->b0; }
	else { f->b0 = al / a0; f->b2 = -al / a0; }
	f->a1 = -2 * c / a0; f->a2 = (1 - al) / a0;
}
static inline float biq(biq_t *f, float x)
{
	double y = f->b0 * x + f->b1 * f->x1 + f->b2 * f->x2 - f->a1 * f->y1 - f->a2 * f->y2;
	f->x2 = f->x1; f->x1 = x; f->y2 = f->y1; f->y1 = y;
	return (float)y;
}
/* Kohinasalpa kuuntelee kohinaa puheen yläpuolelta: kantoaalto hiljentää sen vahvistuksesta riippumatta. Vertailutaso = pelkkä kohina samalla suodattimella. */
#define SQ_HZ 5500
#define SQ_REF 0.218
#define SQ_HANG 6                                /* × 40 ms */

/* ---------------------------------------------------------------- pakettikanavat */
#define PKT_RATE 24000
#define PKT_MAX 4
typedef struct { mix_t mix; dec_t d2, d3, da; double off, half; float pi, pq; } pkt_t;
static pkt_t pkts[PKT_MAX]; static int n_pkts;
static void pkt_init(pkt_t *k)
{
	double r1 = (double)rate / wide.D1; int D2 = (int)(r1 / IQ_RATE);
	mix_set(&k->mix, k->off);
	dec_init(&k->d2, r1, D2, k->half, IQ_RATE - k->half, CHUNK * D2);
	dec_init(&k->d3, IQ_RATE, 1, k->half, k->half + 5000, CHUNK);
	dec_init(&k->da, IQ_RATE, IQ_RATE / PKT_RATE, 3500, PKT_RATE - 3500, CHUNK);
}
static void pkt_run(int nro)
{
	static float re[CHUNK], im[CHUNK], z[CHUNK]; static uint8_t b[1 + CHUNK / (IQ_RATE / PKT_RATE) * 2]; pkt_t *k = &pkts[nro];
	mix_run(&k->mix, k->d2.re + k->d2.n, k->d2.im + k->d2.n);
	dec_run(&k->d2, CHUNK * k->d2.D, k->d3.re + k->d3.n, k->d3.im + k->d3.n);
	dec_run(&k->d3, CHUNK, re, im);
	for (int i = 0; i < CHUNK; i++) {                 /* 1,0 = 10 kHz:n poikkeama: Dopplerin siirtämä satelliittikaan ei leikkaudu */
		k->da.re[k->da.n + i] = atan2f(im[i] * k->pi - re[i] * k->pq, re[i] * k->pi + im[i] * k->pq) * (float)(IQ_RATE / (2 * M_PI) / 10000);
		k->pi = re[i]; k->pq = im[i];
	}
	int n = dec_run(&k->da, CHUNK, re, z);
	b[0] = (uint8_t)nro;
	for (int i = 0; i < n; i++) { float v = re[i] > 0.99f ? 0.99f : re[i] < -0.99f ? -0.99f : re[i]; int16_t o = (int16_t)(v * 32767); memcpy(b + 1 + 2 * i, &o, 2); }
	frame_out('P', b, 1 + (size_t)n * 2);
}

/* ---------------------------------------------------------------- pääohjelma */
static struct { long seq, dial, off; char mode[8], ft[8], sp[8]; int sq; } C = { -1, 0, 0, "usb", "-", "-", 3 };
static bool ctl_read(const char *path)          /* true = uusi rivi */
{
	static FILE *f; char b[128]; long s1, s2, d, o; char m[8], t[8], p[8]; int q;
	if (!f && !(f = fopen(path, "rb"))) return false;
	setvbuf(f, NULL, _IONBF, 0);
	rewind(f);
	size_t n = fread(b, 1, sizeof b - 1, f); b[n] = 0;
	if (sscanf(b, "HR1 %ld %ld %ld %7s %7s %d %7s %ld", &s1, &d, &o, m, t, &q, p, &s2) != 8 || s1 != s2 || s1 == C.seq) return false;
	C.seq = s1; C.dial = d; C.off = o; strcpy(C.mode, m); strcpy(C.ft, t); C.sq = q; strcpy(C.sp, p);
	return true;
}
static struct { bool am, fm, digi, ft8; double side, mid; float att, dec; } M;
static fir_t f1, f2, fa;
static biq_t hp1, hp2, nb;
static void set_mode(void)
{
	static bool th; double half = 1250;            /* päästökaistan puolikas ja keskikohta (Hz) */
	M.am = !strcmp(C.mode, "am"); M.fm = !strcmp(C.mode, "fm"); M.digi = !strcmp(C.mode, "digi");
	M.side = !strcmp(C.mode, "lsb") ? -1 : 1; M.mid = 1500;
	if (!strcmp(C.mode, "cw")) { M.mid = 700; half = 250; }
	if (M.digi) { M.mid = 1600; half = 1500; }
	if (M.am) { M.mid = 0; half = 4000; }
	fir_init(&f1, 95, (M.fm ? 7000.0 : 4600.0) / IQ_RATE);
	fir_init(&f2, M.am ? 63 : 301, half / AF_RATE);
	if (M.fm) { fir_init(&fa, 95, 3400.0 / IQ_RATE); biq_init(&hp1, 'h', AF_RATE, 300, 0.54); biq_init(&hp2, 'h', AF_RATE, 300, 1.31); biq_init(&nb, 'b', IQ_RATE, SQ_HZ, 2.5); }
	/* säätö: puheella nopea nousu ja hidas lasku, digillä hidas, jottei vahva asema pumppaa muita */
	M.att = M.digi ? 0.0005f : 0.02f; M.dec = M.digi ? 0.00002f : 0.00015f;
	ft4 = !strcmp(C.ft, "ft4"); M.ft8 = ft4 || !strcmp(C.ft, "ft8");
	slot_per = ft4 ? 7.5 : 15.0; slot_len = (int)((ft4 ? 7.0 : 14.4) * AF_RATE);
	if (M.ft8 && !th) {
		pthread_t t;
		slot = calloc((size_t)(14.4 * AF_RATE), sizeof(float)); th = true;
		if (!slot || pthread_create(&t, NULL, decoder, NULL)) exit(3);
	}
}

int main(int argc, char **argv)
{
	const char *play = NULL, *ctl = NULL; bool u8 = false; double t0 = -1;
#ifdef _WIN32
	_setmode(_fileno(stdin), _O_BINARY); _setmode(_fileno(stdout), _O_BINARY);
	int wc = 0; LPWSTR *wv = CommandLineToArgvW(GetCommandLineW(), &wc);       /* laitteiden nimet UTF-8:na kuten miniaudiossa */
	for (int i = 1; wv && i < wc && i < argc; i++) {
		int k = WideCharToMultiByte(CP_UTF8, 0, wv[i], -1, NULL, 0, NULL, NULL); char *u = malloc((size_t)k + 1);
		if (u && k) { WideCharToMultiByte(CP_UTF8, 0, wv[i], -1, u, k, NULL, NULL); argv[i] = u; }
	}
#endif
	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--list")) return list_devices();
		else if (!strcmp(argv[i], "--play") && i + 1 < argc) play = argv[++i];
		else if (!strcmp(argv[i], "--ctl") && i + 1 < argc) ctl = argv[++i];
		else if (!strcmp(argv[i], "--rate") && i + 1 < argc) rate = atoi(argv[++i]);
		else if (!strcmp(argv[i], "--fmt") && i + 1 < argc) u8 = !strcmp(argv[++i], "u8");
		else if (!strcmp(argv[i], "--t0") && i + 1 < argc) t0 = atof(argv[++i]);
		else if (!strcmp(argv[i], "--pkt") && i + 1 < argc && n_pkts < PKT_MAX && sscanf(argv[i + 1], "%lf,%lf", &pkts[n_pkts].off, &pkts[n_pkts].half) == 2 && pkts[n_pkts].half >= 4000 && pkts[n_pkts].half <= 18000) { n_pkts++; i++; }
		else { fprintf(stderr, "hfdec: %s?\n", argv[i]); return 2; }
	}
	int D = rate / IQ_RATE, D1 = D % 5 == 0 ? D / 5 : D % 4 == 0 ? D / 4 : 0, D2 = D1 ? D / D1 : 0;
	if (!ctl || rate % IQ_RATE || !D1 || D > 100) { fprintf(stderr, "hfdec --rate n*48000 --fmt u8|s16 --ctl file\n"); return 2; }
	ctl_read(ctl); dial = C.dial; set_mode();
	const int in_n = CHUNK * D, wn = 4;             /* leveän rivin muunnoksia 40 ms:ssa: neljännes näytteistä riittää ja säästää konetta */
	dec_t d2; mix_t mix; memset(&d2, 0, sizeof d2); memset(&mix, 0, sizeof mix);
	wide_init(rate, D1, in_n); mix_set(&mix, (double)C.off);
	for (int k = 0; k < n_pkts; k++) pkt_init(&pkts[k]);
	dec_init(&d2, (double)rate / D1, D2, 20e3, 28e3, CHUNK * D2);
	static spec_t sw, sn; spec_init(&sw, 'W', rate); spec_init(&sn, 'N', IQ_RATE);
	bool playing = play && play_open(play);
	uint8_t *raw = malloc((size_t)in_n * 4); float *const xi = wide.re + wide.n, *const xq = wide.im + wide.n;
	static float ci[CHUNK], cq[CHUNK], hi[FFT_N + CHUNK], hq[FFT_N + CHUNK], af[CHUNK / DECIM], disc[CHUNK]; static int16_t out[CHUNK / DECIM];
	double cpu = cpu_s(); uint64_t cpu_at = 0;
	double ph = 0, dci = 0, dcq = 0, dc = 0, pw = 0; int pn = 0, row = 0, hang = 0; uint64_t total = 0;
	float gain = 1, env = 0, pi = 0, pq = 0, de = 0, sqg = 0; bool open = false;
	const size_t size = u8 ? 2 : 4;
	while (fread(raw, size, (size_t)in_n, stdin) == (size_t)in_n) {
		int n = 0;
		double t = (t0 >= 0 ? t0 : clock_est(total + (uint64_t)in_n)) + (double)total / rate;
		total += (uint64_t)in_n;
		long off0 = C.off;
		if (ctl_read(ctl)) {
			set_mode();
			dial = C.dial; slot_t0 = -1; slot_n = 0;      /* jakso alkaa alusta: kahden taajuuden äänet eivät mene sekaisin */
			env = 0; open = false; hang = 0; pw = 0; pn = 0; de = 0; dc = 0;
			if (C.off != off0) { mix_set(&mix, (double)C.off); memset(d2.re, 0, (size_t)d2.n * 4); memset(d2.im, 0, (size_t)d2.n * 4); }
		}
		/* näytteet liukuluvuiksi ja tasajännite pois (osa virittimistä tekee piikin kaistan keskelle) */
		double si = 0, sq = 0;
		if (u8) for (int i = 0; i < in_n; i++) { xi[i] = (raw[2 * i] - 127.5f) / 128; xq[i] = (raw[2 * i + 1] - 127.5f) / 128; si += xi[i]; sq += xq[i]; }
		else { const int16_t *r = (const int16_t *)raw; for (int i = 0; i < in_n; i++) { xi[i] = r[2 * i] / 32768.0f; xq[i] = r[2 * i + 1] / 32768.0f; si += xi[i]; sq += xq[i]; } }
		double al = total == (uint64_t)in_n ? 1 : 0.1; dci += al * (si / in_n - dci); dcq += al * (sq / in_n - dcq);
		for (int i = 0; i < in_n; i++) { xi[i] -= (float)dci; xq[i] -= (float)dcq; }
		if (strchr(C.sp, 'W')) for (int k = 0; k < wn; k++) spec_add(&sw, xi + k * (in_n / wn), xq + k * (in_n / wn));
		double w;
		mix_run(&mix, d2.re + d2.n, d2.im + d2.n);
		for (int k = 0; k < n_pkts; k++) pkt_run(k);
		wide_next();
		dec_run(&d2, CHUNK * D2, ci, cq);
		memmove(hi, hi + CHUNK, FFT_N * 4); memmove(hq, hq + CHUNK, FFT_N * 4); memcpy(hi + FFT_N, ci, sizeof ci); memcpy(hq + FFT_N, cq, sizeof cq);
		if (++row % 2 == 0) {                         /* noin 12 riviä sekunnissa */
			if (strchr(C.sp, 'N')) { spec_add(&sn, hi + CHUNK, hq + CHUNK); spec_out(&sn, (int32_t)C.off); }
			if (strchr(C.sp, 'W')) spec_out(&sw, 0);
		}
		double nz = 0; w = -M.side * 2 * M_PI * M.mid / AF_RATE;
		for (int i = 0; i < CHUNK; i++) {
			float re, im, a;
			fir_push(&f1, ci[i], cq[i]);
			if (M.fm) {                                   /* vaiheen muutos näytteestä toiseen, 1,0 = 5 kHz:n poikkeama */
				fir_get(&f1, &re, &im);
				pw += (double)re * re + (double)im * im; pn++;
				disc[i] = atan2f(im * pi - re * pq, re * pi + im * pq) * (float)(IQ_RATE / (2 * M_PI) / 5000); pi = re; pq = im;
				float z = biq(&nb, disc[i]); nz += (double)z * z;
				fir_push(&fa, disc[i], 0);
				if (i % DECIM != DECIM - 1) continue;
				fir_get(&fa, &re, &im);
				a = biq(&hp2, biq(&hp1, re));                /* CTCSS-ääni pois */
				de += 0.145f * (a - de);                     /* jälkikorostus 6 dB/oktaavi 300 Hz:stä ylöspäin */
				af[n++] = de * 2.6f;
				continue;
			}
			if (i % DECIM != DECIM - 1) continue;
			fir_get(&f1, &re, &im);
			float c = (float)cos(ph), s = (float)sin(ph);
			fir_push(&f2, re * c - im * s, re * s + im * c);
			fir_get(&f2, &re, &im);
			pw += (double)re * re + (double)im * im; pn++;
			if (M.am) { float m = sqrtf(re * re + im * im); dc += (m - dc) * 0.0005; a = (float)(m - dc); }
			else a = re * c + im * s;                  /* takaisin äänitaajuudelle, reaaliosa */
			ph += w; if (ph > M_PI) ph -= 2 * M_PI; if (ph < -M_PI) ph += 2 * M_PI;
			af[n++] = a;
		}
		if (M.ft8) slot_feed(af, n, t);
		bool was = open;
		if (M.fm) {
			double quiet = 10 * log10(SQ_REF / (nz / CHUNK + 1e-12)), th = C.sq ? 1.5 + 0.9 * C.sq : -99;      /* dB, kuinka paljon kohina on hiljentynyt */
			if (quiet > (open ? th - 1.5 : th)) { open = true; hang = SQ_HANG; } else if (hang > 0) hang--; else open = false;
		} else open = true;
		for (int i = 0; i < n; i++) {
			float v;
			if (M.fm) { sqg += 0.02f * ((open ? 1 : 0) - sqg); v = af[i] * sqg; }
			else {
				float m = fabsf(af[i]);
				env += (m > env ? M.att : M.dec) * (m - env);
				gain = (M.digi ? 0.12f : 0.25f) / (env > 1e-7f ? env : 1e-7f);
				v = af[i] * gain;
			}
			v = v > 0.95f ? 0.95f : v < -0.95f ? -0.95f : v;
			if (playing) ring_put(M.digi ? v * 0.25f : v);        /* WSJT-X:n tasomittari noin 55 dB: varaa vahvoille asemille */
			out[i] = (int16_t)(v * 32767);
		}
		frame_out('A', out, (size_t)n * 2);
		if (pn >= (M.fm ? IQ_RATE : AF_RATE) / 2 || (was != open && pn)) {
			char js[80];
			snprintf(js, sizeof js, "{\"lvl\":%.1f,\"sq\":%d}", 10 * log10(pw / pn + 1e-15), open);
			json_out(js); pw = 0; pn = 0;
		}
		if (total - cpu_at >= 10 * (uint64_t)rate) {
			char js[80]; double c = cpu_s();
			snprintf(js, sizeof js, "{\"load\":%.1f,\"lost\":%.1f}", 100 * (c - cpu) * rate / (double)(total - cpu_at), lost);
			json_out(js); cpu = c; cpu_at = total;
		}
	}
	return 0;
}
