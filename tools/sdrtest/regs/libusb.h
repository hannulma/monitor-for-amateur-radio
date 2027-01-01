// Simuloitu libusb: pitää RTL2832U:n ja virittimen rekisterit muistissa avausten yli kuten oikea, virrallinen tikku.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <sys/time.h>
typedef struct libusb_context libusb_context; typedef struct libusb_device libusb_device; typedef struct libusb_device_handle libusb_device_handle;
struct libusb_device_descriptor { uint16_t idVendor, idProduct; uint8_t iManufacturer, iProduct, iSerialNumber; };
enum libusb_transfer_status { LIBUSB_TRANSFER_COMPLETED, LIBUSB_TRANSFER_ERROR, LIBUSB_TRANSFER_TIMED_OUT, LIBUSB_TRANSFER_CANCELLED, LIBUSB_TRANSFER_STALL, LIBUSB_TRANSFER_NO_DEVICE, LIBUSB_TRANSFER_OVERFLOW };
struct libusb_transfer { enum libusb_transfer_status status; int actual_length, length; void *user_data; unsigned char *buffer; };
#define LIBUSB_CALL
#define LIBUSB_ENDPOINT_IN 0x80
#define LIBUSB_ENDPOINT_OUT 0
#define LIBUSB_REQUEST_TYPE_VENDOR 0x40
#define LIBUSB_ERROR_ACCESS -3
#define LIBUSB_ERROR_NO_DEVICE -4
#define LIBUSB_ERROR_BUSY -6
#define LIBUSB_ERROR_INTERRUPTED -10
#define LIBUSB_ERROR_TIMEOUT -7
#define LIBUSB_SUCCESS 0
int libusb_get_port_numbers(libusb_device *d, uint8_t *p, int n); uint8_t libusb_get_bus_number(libusb_device *d); uint8_t libusb_get_device_address(libusb_device *d);
int libusb_control_transfer(libusb_device_handle *h, uint8_t type, uint8_t req, uint16_t value, uint16_t index, unsigned char *data, uint16_t len, unsigned int timeout);
int libusb_init(libusb_context **c); void libusb_exit(libusb_context *c);
ptrdiff_t libusb_get_device_list(libusb_context *c, libusb_device ***l); void libusb_free_device_list(libusb_device **l, int u);
int libusb_get_device_descriptor(libusb_device *d, struct libusb_device_descriptor *x);
int libusb_open(libusb_device *d, libusb_device_handle **h); void libusb_close(libusb_device_handle *h); libusb_device *libusb_get_device(libusb_device_handle *h);
int libusb_get_string_descriptor_ascii(libusb_device_handle *h, uint8_t i, unsigned char *s, int n);
int libusb_kernel_driver_active(libusb_device_handle *h, int i); int libusb_detach_kernel_driver(libusb_device_handle *h, int i); int libusb_attach_kernel_driver(libusb_device_handle *h, int i);
int libusb_claim_interface(libusb_device_handle *h, int i); int libusb_release_interface(libusb_device_handle *h, int i); int libusb_reset_device(libusb_device_handle *h);
struct libusb_transfer *libusb_alloc_transfer(int n); void libusb_free_transfer(struct libusb_transfer *t); int libusb_submit_transfer(struct libusb_transfer *t); int libusb_cancel_transfer(struct libusb_transfer *t);
int libusb_bulk_transfer(libusb_device_handle *h, unsigned char e, unsigned char *d, int n, int *a, unsigned int t);
int libusb_handle_events_timeout_completed(libusb_context *c, struct timeval *tv, int *done);
#define libusb_fill_bulk_transfer(...) ((void)0)
