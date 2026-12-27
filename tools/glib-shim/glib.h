/* Monitor for Amateur Radio: pieni korvike GLibin jonoille ja tavutaulukoille (dumpvdl2 käyttää GLibistä vain näitä). MIT.
 * A small stand-in for the parts of GLib that dumpvdl2 uses: thread-safe queues and growing byte arrays. */
#ifndef BMM_GLIB_SHIM_H
#define BMM_GLIB_SHIM_H
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef unsigned int guint;
typedef int gint, gboolean;
typedef void *gpointer;
typedef uint8_t guint8;
#ifndef TRUE
#define TRUE 1
#define FALSE 0
#endif

typedef struct bmm_qnode { struct bmm_qnode *next; void *data; } bmm_qnode;
typedef struct { pthread_mutex_t m; pthread_cond_t c; bmm_qnode *head, *tail; int len, waiting; } GAsyncQueue;

static inline GAsyncQueue *g_async_queue_new(void) {
	GAsyncQueue *q = calloc(1, sizeof *q);
	if (!q) abort();
	pthread_mutex_init(&q->m, NULL);
	pthread_cond_init(&q->c, NULL);
	return q;
}
static inline void g_async_queue_lock(GAsyncQueue *q) { pthread_mutex_lock(&q->m); }
static inline void g_async_queue_unlock(GAsyncQueue *q) { pthread_mutex_unlock(&q->m); }
static inline int g_async_queue_length_unlocked(GAsyncQueue *q) { return q->len - q->waiting; }
static inline int g_async_queue_length(GAsyncQueue *q) {
	int n; pthread_mutex_lock(&q->m); n = q->len - q->waiting; pthread_mutex_unlock(&q->m); return n;
}
static inline void g_async_queue_push(GAsyncQueue *q, void *data) {
	bmm_qnode *n = calloc(1, sizeof *n);
	if (!n) abort();
	n->data = data;
	pthread_mutex_lock(&q->m);
	if (q->tail) q->tail->next = n; else q->head = n;
	q->tail = n; q->len++;
	pthread_cond_signal(&q->c);
	pthread_mutex_unlock(&q->m);
}
static inline void *g_async_queue_pop_unlocked(GAsyncQueue *q) {
	bmm_qnode *n; void *d;
	q->waiting++;
	while (!q->head) pthread_cond_wait(&q->c, &q->m);
	q->waiting--;
	n = q->head; q->head = n->next; if (!q->head) q->tail = NULL; q->len--;
	d = n->data; free(n);
	return d;
}
static inline void *g_async_queue_pop(GAsyncQueue *q) {
	void *d; pthread_mutex_lock(&q->m); d = g_async_queue_pop_unlocked(q); pthread_mutex_unlock(&q->m); return d;
}

typedef struct { uint8_t *data; guint len, cap; } GByteArray;
static inline GByteArray *g_byte_array_new(void) { GByteArray *a = calloc(1, sizeof *a); if (!a) abort(); return a; }
static inline GByteArray *g_byte_array_append(GByteArray *a, const uint8_t *d, guint n) {
	if (a->len + n > a->cap) {
		guint cap = (a->len + n) * 2 + 64; uint8_t *p = realloc(a->data, cap);
		if (!p) abort();
		a->data = p; a->cap = cap;
	}
	if (n) memcpy(a->data + a->len, d, n);
	a->len += n;
	return a;
}
static inline uint8_t *g_byte_array_free(GByteArray *a, gboolean free_segment) {
	uint8_t *d = a->data;
	if (free_segment) { free(d); d = NULL; }
	free(a);
	return d;
}
#ifdef __cplusplus
}
#endif
#endif
