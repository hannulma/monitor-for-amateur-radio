/* Simuloitu Airspy R2 tai Mini testejä varten: libairspyn ne funktiot, joita tools/airspyrx käyttää, ja USB-luettelo (usblist.h).
 * Näytteet lasketaan samoista tiedostoista kuin simuloidun RTL-SDR-tikun. Ei koskaan mukaan julkaisuun. Asetukset: fake_common.h. MIT. */
#include "fake_common.h"
#include "airspy.h"
#include "usblist.h"
#include <pthread.h>

struct airspy_device { int n; uint32_t rate, freq; int gain; airspy_sample_block_cb_fn cb; void *ctx; volatile int run, stop; pthread_t th; };

int usb_list(usbdev_t *out, int max, int claim) {
	int k; load(); (void)claim;
	for (k = 0; k < n_spies && k < max; k++) { int hide = open_err == -3 || open_err == -12; out[k].serial = hide ? 0 : spies[k].sn; out[k].err = hide || (claim && open_err) ? open_err : 0; }
	return k;
}
int airspy_open_sn(struct airspy_device **d, uint64_t sn) {
	int k; load();
	for (k = 0; k < n_spies && !open_err; k++) if (spies[k].sn == sn) { *d = calloc(1, sizeof **d); (*d)->n = k; return AIRSPY_SUCCESS; }
	return AIRSPY_ERROR_NOT_FOUND;
}
int airspy_close(struct airspy_device *d) { airspy_stop_rx(d); free(d); return AIRSPY_SUCCESS; }
int airspy_get_samplerates(struct airspy_device *d, uint32_t *b, const uint32_t len) { if (!len) *b = 2; else { b[0] = spies[d->n].rates[0]; if (len > 1) b[1] = spies[d->n].rates[1]; } return AIRSPY_SUCCESS; }
int airspy_set_samplerate(struct airspy_device *d, uint32_t r) { if (r != spies[d->n].rates[0] && r != spies[d->n].rates[1]) return AIRSPY_ERROR_INVALID_PARAM; d->rate = r; return AIRSPY_SUCCESS; }
int airspy_version_string_read(struct airspy_device *d, char *v, uint8_t len) { (void)d; snprintf(v, len, "AirSpy NOS v1.0.0-rc10 simulated"); return AIRSPY_SUCCESS; }
int airspy_set_sample_type(struct airspy_device *d, enum airspy_sample_type t) { (void)d; return t == AIRSPY_SAMPLE_FLOAT32_IQ ? AIRSPY_SUCCESS : AIRSPY_ERROR_UNSUPPORTED; }
int airspy_set_packing(struct airspy_device *d, uint8_t v) { (void)d; (void)v; return AIRSPY_SUCCESS; }
int airspy_set_freq(struct airspy_device *d, const uint32_t f) { d->freq = f; return AIRSPY_SUCCESS; }
int airspy_set_linearity_gain(struct airspy_device *d, uint8_t g) { d->gain = g; return AIRSPY_SUCCESS; }
int airspy_set_rf_bias(struct airspy_device *d, uint8_t v) { (void)d; fprintf(stderr, "fake: bias %d\n", v); return AIRSPY_SUCCESS; }
int airspy_is_streaming(struct airspy_device *d) { return d->run ? AIRSPY_TRUE : AIRSPY_ERROR_STREAMING_STOPPED; }
const char *airspy_error_name(enum airspy_error e) { (void)e; return "simulated"; }

/* 8-bittinen I/Q-tiedosto laitteen nopeudelle: 16 näytteen ikkunoitu sinc, vaiheet valmiina taulukossa */
#define PH 512
static float sinc_t[PH + 1][16];
static void sinc_init(double cut) {
	int p, k; for (p = 0; p <= PH; p++) for (k = 0; k < 16; k++) { double x = k - 7 - (double)p / PH, w = 0.5 + 0.5 * cos(M_PI * x / 8.5); sinc_t[p][k] = (float)((fabs(x) < 1e-9 ? 1 : sin(M_PI * x * cut) / (M_PI * x * cut)) * w * cut); }
}
static void *feeder(void *arg) {
	struct airspy_device *d = arg; int n = 65536, k, s, z; float *b = malloc(n * 8); double t0 = now(), sent = 0; long blocks = 0;
	sinc_init(1.0);
	while (!d->stop) {
		airspy_transfer t = {d, d->ctx, b, n, 0, AIRSPY_SAMPLE_FLOAT32_IQ}; int iq = -1;
		if (lose_after >= 0 && blocks >= lose_after) break;
		for (s = 0; s < n_src; s++) if (src[s].iq && fabs(src[s].hz - d->freq) < 1000) iq = s;
		if (iq >= 0) {
			double fr = src[iq].hz == 1090e6 ? 2400000.0 : src[iq].hz == 162e6 ? 1536000.0 : src[iq].hz > 129e6 && src[iq].hz < 133e6 ? 1200000.0 : 1050000.0, step = fr / d->rate, pos = src[iq].pos; long len = src[iq].n / 2;
			for (k = 0; k < n; k++) {
				long p = (long)pos; const float *h = sinc_t[(int)((pos - p) * PH)]; float i = 0, q = 0;
				if (p + 16 < len) { const uint8_t *u = src[iq].iq + 2 * p; for (z = 0; z < 16; z++) { i += h[z] * (u[2 * z] - 127.5f); q += h[z] * (u[2 * z + 1] - 127.5f); } }
				b[2 * k] = i / 255; b[2 * k + 1] = q / 255;                /* libairspyn I/Q: täysi alue = 0,5 */
				if ((pos += step) >= len - 16) pos = 0;
			}
			src[iq].pos = pos;
		} else for (k = 0; k < n; k++) { double i, q; mix(d->freq, d->rate, &i, &q); b[2 * k] = (float)(i / 255); b[2 * k + 1] = (float)(q / 255); }
		if (d->stop || d->cb(&t)) break;
		blocks++; sent += (double)n / d->rate;
		if (!fast) nap(sent - (now() - t0));
	}
	d->run = 0; free(b); return NULL;
}
int airspy_start_rx(struct airspy_device *d, airspy_sample_block_cb_fn cb, void *ctx) {
	d->cb = cb; d->ctx = ctx; d->stop = 0; d->run = 1; utc_align();
	return pthread_create(&d->th, NULL, feeder, d) ? AIRSPY_ERROR_THREAD : AIRSPY_SUCCESS;
}
int airspy_stop_rx(struct airspy_device *d) { if (d->cb) { d->stop = 1; pthread_join(d->th, NULL); d->cb = NULL; } return AIRSPY_SUCCESS; }
