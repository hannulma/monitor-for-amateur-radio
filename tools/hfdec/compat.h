/* Windowsin C-kirjastossa ei ole stpcpy-funktiota, jota ft8_lib käyttää (tools/build_sdr.sh). MIT. */
#ifndef BMM_COMPAT_H
#define BMM_COMPAT_H
#include <string.h>
static inline char *stpcpy(char *d, const char *s) { size_t n = strlen(s); memcpy(d, s, n + 1); return d + n; }
#endif
