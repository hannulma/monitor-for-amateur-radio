/* Airspy-laitteiden luettelo USB-väylältä. Oikea toteutus usblist.c, testien simuloitu laite tools/sdrtest/fake_airspy.c. MIT. */
#ifndef BMM_USBLIST_H
#define BMM_USBLIST_H
#include <stdint.h>
typedef struct { uint64_t serial; int err; } usbdev_t;      /* err: 0 = avattavissa, muuten libusb-virhe (-3 oikeus, -6 varattu, -12 ajuri) */
int usb_list(usbdev_t *out, int max, int claim);            /* claim = varaa liitännän hetkeksi: kertoo, käyttääkö toinen ohjelma laitetta */
#endif
