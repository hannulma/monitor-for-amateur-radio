/* Airspy R2:n ja Minin haku USB-väylältä. libairspy kertoo vain "ei löydy", vaikka syynä olisi oikeus, ajuri tai toinen ohjelma,
 * joten syy selvitetään tässä suoraan libusb:llä. Osa ohjelmaa Monitor for Amateur Radio, MIT. */
#include "usblist.h"
#include <libusb.h>
#include <stdlib.h>
#include <string.h>

#define VID 0x1d50
#define PID 0x60a1

int usb_list(usbdev_t *out, int max, int claim)
{
	libusb_context *ctx; libusb_device **list; ssize_t n; int k = 0;
	if (libusb_init(&ctx)) return -1;
	n = libusb_get_device_list(ctx, &list);
	for (ssize_t i = 0; i < n && k < max; i++) {
		struct libusb_device_descriptor d; libusb_device_handle *h; unsigned char s[64]; int r;
		if (libusb_get_device_descriptor(list[i], &d) || d.idVendor != VID || d.idProduct != PID) continue;
		out[k].serial = 0;
		out[k].err = libusb_open(list[i], &h);
		if (!out[k].err) {
			r = libusb_get_string_descriptor_ascii(h, d.iSerialNumber, s, sizeof s - 1);
			if (r > 0) { char *p; s[r] = 0; p = strrchr((char *)s, ':'); out[k].serial = strtoull(p ? p + 1 : (char *)s, NULL, 16); }      /* "AIRSPY SN:0123456789ABCDEF" */
			else out[k].err = r < 0 ? r : -1;
			if (claim && !out[k].err) { out[k].err = libusb_claim_interface(h, 0); if (!out[k].err) libusb_release_interface(h, 0); }
			libusb_close(h);
		}
		k++;
	}
	if (n >= 0) libusb_free_device_list(list, 1);
	libusb_exit(ctx);
	return k;
}
