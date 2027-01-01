/* Monitor for Amateur Radio: testi ilman tikkua. Jääkö HF-kuuntelusta (suora näytteenotto) vastaanotinpiiriin asetuksia, jotka estävät muun kuuntelun?
   Oikea librtlsdr ajetaan simuloitua piiriä vasten: rekisterit säilyvät ohjelmasta toiseen, kuten tikussa, jossa on virta. Tulosta verrataan tikkuun, joka on juuri kytketty.
   Löytyi 1.1.2027: FC0013:lla, FC0012:lla, E4000:lla ja FC2580:lla toinen AD-muunnin jäi pois päältä (rekisteri 0:08), eikä mitään kuulunut ennen tikun irrottamista. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "libusb.h"
#include "rtl-sdr.h"
static int reg[4][0x10000], tun[256][256], ptr_[256]; static int chip;          // -1 = ohjelma ei ole kirjoittanut (käynnistysarvo)
static const struct { const char *n; int addr, r, v; } CH[] = {{"E4000", 0xc8, 2, 0x40}, {"FC0012", 0xc6, 0, 0xa1}, {"FC0013", 0xc6, 0, 0xa3}, {"FC2580", 0xac, 1, 0x56}, {"R820T", 0x34, 0, 0x69}, {"R828D", 0x74, 0, 0x69}};
static void power(int c) { memset(reg, 0xff, sizeof reg); memset(tun, 0xff, sizeof tun); chip = c; }
int libusb_control_transfer(libusb_device_handle *h, uint8_t type, uint8_t req, uint16_t value, uint16_t index, unsigned char *d, uint16_t len, unsigned int t) {
  int in = type & 0x80, blk = (index >> 8) & 15, demod = blk == 0 && (value & 0x20), i;
  if (blk == 6) {          // I2C: virittimen rekisterit
    int a = value & 255; if (a != CH[chip].addr) return -9;
    if (in) { for (i = 0; i < len; i++) { int k = (ptr_[a] + i) & 255; d[i] = k == CH[chip].r ? CH[chip].v : tun[a][k] < 0 ? 0xff : tun[a][k]; } return len; }
    ptr_[a] = d[0]; for (i = 1; i < len; i++) tun[a][(d[0] + i - 1) & 255] = d[i]; return len;
  }
  int *R = demod ? &reg[0][((index & 15) << 8) | (value >> 8)] : &reg[blk][value];
  for (i = 0; i < len; i++) { if (in) d[i] = R[i] < 0 ? 0 : R[i]; else R[i] = d[i]; } return len;
}
int libusb_get_port_numbers(libusb_device *d, uint8_t *p, int n) { p[0] = 1; p[1] = 2; return 2; } uint8_t libusb_get_bus_number(libusb_device *d) { return 3; } uint8_t libusb_get_device_address(libusb_device *d) { return 7; }
static int dev0; static libusb_device *list_[2];
int libusb_init(libusb_context **c) { return 0; } void libusb_exit(libusb_context *c) {}
ptrdiff_t libusb_get_device_list(libusb_context *c, libusb_device ***l) { list_[0] = (void *)&dev0; *l = list_; return 1; } void libusb_free_device_list(libusb_device **l, int u) {}
int libusb_get_device_descriptor(libusb_device *d, struct libusb_device_descriptor *x) { x->idVendor = 0x0bda; x->idProduct = 0x2838; x->iManufacturer = 1; x->iProduct = 2; x->iSerialNumber = 3; return 0; }
int libusb_open(libusb_device *d, libusb_device_handle **h) { *h = (void *)&dev0; return 0; } void libusb_close(libusb_device_handle *h) {} libusb_device *libusb_get_device(libusb_device_handle *h) { return (void *)&dev0; }
int libusb_get_string_descriptor_ascii(libusb_device_handle *h, uint8_t i, unsigned char *s, int n) { return snprintf((char *)s, n, "%s", i == 1 ? "Realtek" : i == 2 ? "RTL2838UHIDIR" : "00000001"); }
int libusb_kernel_driver_active(libusb_device_handle *h, int i) { return 0; } int libusb_detach_kernel_driver(libusb_device_handle *h, int i) { return 0; } int libusb_attach_kernel_driver(libusb_device_handle *h, int i) { return 0; }
int libusb_claim_interface(libusb_device_handle *h, int i) { return 0; } int libusb_release_interface(libusb_device_handle *h, int i) { return 0; } int libusb_reset_device(libusb_device_handle *h) { return 0; }
struct libusb_transfer *libusb_alloc_transfer(int n) { return 0; } void libusb_free_transfer(struct libusb_transfer *t) {} int libusb_submit_transfer(struct libusb_transfer *t) { return -1; } int libusb_cancel_transfer(struct libusb_transfer *t) { return 0; }
int libusb_bulk_transfer(libusb_device_handle *h, unsigned char e, unsigned char *d, int n, int *a, unsigned int t) { return -1; } int libusb_handle_events_timeout_completed(libusb_context *c, struct timeval *tv, int *done) { return 0; }
int libusb_dev_mem_free(libusb_device_handle *h, unsigned char *b, size_t n) { return 0; } unsigned char *libusb_dev_mem_alloc(libusb_device_handle *h, size_t n) { return 0; }

static int S[4][0x10000], ST[256][256];
static void run(int ds, uint32_t rate, uint32_t hz, int gain, int close) {          // samat kutsut samassa järjestyksessä kuin rtl_sdr
  rtlsdr_dev_t *d = 0; if (rtlsdr_open(&d, 0) < 0) { puts("avaus epäonnistui"); exit(2); }
  if (ds) rtlsdr_set_direct_sampling(d, ds);
  rtlsdr_set_sample_rate(d, rate); rtlsdr_set_center_freq(d, hz);
  if (gain < 0) rtlsdr_set_tuner_gain_mode(d, 0); else { rtlsdr_set_tuner_gain_mode(d, 1); rtlsdr_set_tuner_gain(d, gain); }
  rtlsdr_reset_buffer(d); memcpy(S, reg, sizeof reg); memcpy(ST, tun, sizeof tun);
  if (close) rtlsdr_close(d);          // 0 = ohjelma lopetettiin väkisin, eikä se ehtinyt palauttaa mitään
}
int rtlsdr_get_device_port(uint32_t index, char *out, int size);
int main(void) {
  char port[64] = ""; if (rtlsdr_get_device_port(0, port, sizeof port) || strcmp(port, "3-1.2@7") || rtlsdr_get_device_port(1, port, sizeof port) != -2) { printf("USB port: %s\n", port); return 3; }
  static int A[4][0x10000], AT[256][256]; int bad = 0;
  static const struct { const char *n; uint32_t rate, hz; } U[] = {{"AIS", 1536000, 162000000}, {"VDL2", 1050000, 136850000}, {"ADS-B", 2400000, 900000000}};
  for (int c = 0; c < 6; c++) for (int ds = 1; ds <= 2; ds++) for (int cl = 0; cl < 2; cl++) for (int u = 0; u < 3; u++) {
    power(c); run(0, U[u].rate, U[u].hz, 190, 1); memcpy(A, S, sizeof S); memcpy(AT, ST, sizeof ST);
    power(c); run(ds, 1200000, 14150000, -1, cl); run(0, U[u].rate, U[u].hz, 190, 1);
    for (int b = 0; b < 4; b++) for (int i = 0; i < 0x10000; i++) if (A[b][i] != S[b][i]) { bad++; printf("%s, HF (%s)%s -> %s: %s %x:%02x is %02x, on a fresh stick %s%02x\n", CH[c].n, ds == 2 ? "Q" : "I", cl ? "" : ", killed", U[u].n, b ? "register" : "demod register", b ? b : i >> 8, b ? i : i & 255, S[b][i] & 255, A[b][i] < 0 ? "the power-on value, not " : "", A[b][i] & 255); }
    for (int a = 0; a < 256; a++) for (int i = 0; i < 256; i++) if ((AT[a][i] & 255) != (ST[a][i] & 255)) { bad++; printf("%s -> %s: tuner register %02x is %02x, on a fresh stick %02x\n", CH[c].n, U[u].n, i, ST[a][i] & 255, AT[a][i] & 255); }
  }
  printf("registers left over from HF: %d\n", bad); return bad != 0;
}
