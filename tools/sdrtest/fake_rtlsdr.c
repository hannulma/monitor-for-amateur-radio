/* Simuloitu RTL-SDR-tikku testejä varten: sama rajapinta kuin librtlsdr:ssä, mutta näytteet lasketaan tiedostoista.
 * Käännetään rtl_test-, rtl_fm- ja rtl_sdr-ohjelmiin librtlsdr:n tilalle (tools/build_sdr.sh <kansio> fake), jolloin koko ketju
 * tikusta karttaan voidaan ajaa oikeilla ohjelmilla ilman laitetta. Ei koskaan mukaan julkaisuun. Asetukset: fake_common.h.
 */
#include "fake_common.h"

typedef void (*rtlsdr_read_async_cb_t)(unsigned char *buf, uint32_t len, void *ctx);
typedef struct rtlsdr_dev { uint32_t freq, rate; int direct; volatile int stop, testmode; uint8_t cnt; } rtlsdr_dev_t;
enum rtlsdr_tuner { RTLSDR_TUNER_UNKNOWN = 0, RTLSDR_TUNER_R820T = 5 };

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
		double i, q;
		mix(d->freq, d->rate, &i, &q);
		i += 127.5; q += 127.5;
		b[k] = i < 0 ? 0 : i > 255 ? 255 : (uint8_t)i; b[k + 1] = q < 0 ? 0 : q > 255 ? 255 : (uint8_t)q;
	}
}
int rtlsdr_read_async(rtlsdr_dev_t *d, rtlsdr_read_async_cb_t cb, void *ctx, uint32_t num, uint32_t len) {
	uint8_t *b; double t0 = now(), sent = 0; long n = 0;
	(void)num; if (!len) len = 262144;
	utc_align();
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
