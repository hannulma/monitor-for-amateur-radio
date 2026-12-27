/* hfdec – HF-vastaanotin SDR-tikulle: Monitor for Amateur Radion oma apuohjelma (MIT, kuten itse ohjelma).
 *
 * Lukee I/Q-näytteet (16-bittinen, little endian, 48 kS/s; "rtl_fm -M raw -s 48000") standardisyötteestä, ilmaisee puheen tai
 * digilähetteen, purkaa FT8:n ja FT4:n (ft8_lib, MIT) ja soittaa äänen haluttaessa äänilaitteeseen, josta esim. WSJT-X lukee sen
 * (miniaudio, public domain). Ei lähetä mitään eikä avaa verkkoyhteyksiä.
 *
 *   hfdec --mode usb|lsb|cw|am|digi [--ft8|--ft4] [--pcm] [--play <laitteen nimen osa>] [--t0 <unix-aika>]
 *   hfdec --list                      äänilähdöt JSON-listana
 *
 * Tuloste: kehyksiä [tyyppi 1 tavu][pituus 2 tavua, LE][sisältö]. J = JSON-teksti, A = ääni (12 kHz, 16-bittinen mono, vain --pcm).
 * JSON: {"lvl": dBFS} puolen sekunnin välein, {"dec": [{"snr","dt","hz","msg"}…], "t": jakson alku, "m": "FT8"|"FT4"}, {"play": nimi}, {"err": teksti}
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
#include <ft8/decode.h>
#include <ft8/encode.h>
#include <ft8/message.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define IQ_RATE 48000
#define AF_RATE 12000
#define DECIM (IQ_RATE / AF_RATE)
#define CHUNK 1920                       /* 40 ms I/Q-näytteitä kerrallaan */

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

/* ---------------------------------------------------------------- suodattimet */
typedef struct { int n, pos; float *h, *re, *im; } fir_t;

static void fir_init(fir_t *f, int n, double cut)          /* ikkunoitu sinc (Blackman), cut = rajataajuus / näytetaajuus */
{
	double sum = 0;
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
	const float *a = f->re + f->pos, *b = f->im + f->pos;
	float r = 0, i = 0;
	for (int k = 0; k < f->n; k++) { r += f->h[k] * a[k]; i += f->h[k] * b[k]; }
	*re = r; *im = i;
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

typedef struct { float *a; int n; double t0; } job_t;
static job_t job; static bool job_ready; static bool ft4;
static pthread_mutex_t job_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t job_cond = PTHREAD_COND_INITIALIZER;

static void decode_slot(const job_t *j)
{
	monitor_t mon;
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
	p = (size_t)snprintf(js, sizeof js, "{\"t\":%.0f,\"m\":\"%s\",\"dec\":[", j->t0, ft4 ? "FT4" : "FT8");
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
	job_t j = { malloc((size_t)slot_len * sizeof(float)), slot_len, slot_t0 };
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
static double clock_est(uint64_t have)
{
	static double est, win; static uint64_t next;
	double off = now_s() - (double)have / IQ_RATE;
	if (!next) { est = win = off; next = have + 5 * IQ_RATE; }
	if (off < win) win = off;
	if (win < est) est = win;
	if (have >= next) { est = win; win = off; next = have + 5 * IQ_RATE; }
	return est;
}

/* ---------------------------------------------------------------- pääohjelma */
int main(int argc, char **argv)
{
	const char *mode = "usb", *play = NULL; bool pcm = false, ft8 = false; double t0 = -1;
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
		else if (!strcmp(argv[i], "--mode") && i + 1 < argc) mode = argv[++i];
		else if (!strcmp(argv[i], "--play") && i + 1 < argc) play = argv[++i];
		else if (!strcmp(argv[i], "--t0") && i + 1 < argc) t0 = atof(argv[++i]);
		else if (!strcmp(argv[i], "--pcm")) pcm = true;
		else if (!strcmp(argv[i], "--ft8")) ft8 = true;
		else if (!strcmp(argv[i], "--ft4")) ft8 = ft4 = true;
		else { fprintf(stderr, "hfdec: %s?\n", argv[i]); return 2; }
	}
	bool am = !strcmp(mode, "am"), digi = !strcmp(mode, "digi");
	double side = !strcmp(mode, "lsb") ? -1 : 1, mid = 1500, half = 1250;      /* päästökaistan keskikohta ja puolikas (Hz) */
	if (!strcmp(mode, "cw")) { mid = 700; half = 250; }
	if (digi) { mid = 1600; half = 1500; }
	if (am) { mid = 0; half = 4000; }
	fir_t f1, f2;
	fir_init(&f1, 95, 4600.0 / IQ_RATE);
	fir_init(&f2, am ? 63 : 301, half / AF_RATE);
	slot_per = ft4 ? 7.5 : 15.0; slot_len = (int)((ft4 ? 7.0 : 14.4) * AF_RATE);
	if (ft8) {
		pthread_t th;
		slot = calloc((size_t)slot_len, sizeof(float));
		if (!slot || pthread_create(&th, NULL, decoder, NULL)) return 3;
	}
	bool playing = play && play_open(play);
	int16_t iq[CHUNK * 2]; int16_t out[CHUNK / DECIM]; float af[CHUNK / DECIM];
	double ph = 0, w = -side * 2 * M_PI * mid / AF_RATE, dc = 0, pw = 0; int pn = 0; uint64_t total = 0;
	float gain = 1, env = 0;
	/* säätö: puheella nopea nousu ja hidas lasku, digillä hidas, jottei vahva asema pumppaa muita */
	float att = digi ? 0.0005f : 0.02f, dec = digi ? 0.00002f : 0.00015f;
	size_t got;
	while ((got = fread(iq, 4, CHUNK, stdin)) == CHUNK) {
		int n = 0;
		double t = (t0 >= 0 ? t0 : clock_est(total + got)) + (double)total / IQ_RATE;
		total += got;
		for (int i = 0; i < CHUNK; i++) {
			float re, im, a;
			fir_push(&f1, iq[2 * i] / 32768.0f, iq[2 * i + 1] / 32768.0f);
			if (i % DECIM != DECIM - 1) continue;
			fir_get(&f1, &re, &im);
			float c = (float)cos(ph), s = (float)sin(ph);
			fir_push(&f2, re * c - im * s, re * s + im * c);
			fir_get(&f2, &re, &im);
			pw += re * re + im * im; pn++;
			if (am) { float m = sqrtf(re * re + im * im); dc += (m - dc) * 0.0005; a = (float)(m - dc); }
			else a = re * c + im * s;                  /* takaisin äänitaajuudelle, reaaliosa */
			ph += w; if (ph > M_PI) ph -= 2 * M_PI; if (ph < -M_PI) ph += 2 * M_PI;
			af[n++] = a;
		}
		if (ft8) slot_feed(af, n, t);
		for (int i = 0; i < n; i++) {
			float m = fabsf(af[i]);
			env += (m > env ? att : dec) * (m - env);
			gain = (digi ? 0.12f : 0.25f) / (env > 1e-7f ? env : 1e-7f);
			float v = af[i] * gain;
			v = v > 0.95f ? 0.95f : v < -0.95f ? -0.95f : v;
			if (playing) ring_put(digi ? v * 0.25f : v);        /* WSJT-X:n tasomittari noin 55 dB: varaa vahvoille asemille */
			out[i] = (int16_t)(v * 32767);
		}
		if (pcm) frame_out('A', out, (size_t)n * 2);
		if (pn >= AF_RATE / 2) {
			char js[80];
			snprintf(js, sizeof js, "{\"lvl\":%.1f}", 10 * log10(pw / pn + 1e-15));
			json_out(js); pw = 0; pn = 0;
		}
	}
	return 0;
}
