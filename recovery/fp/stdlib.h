/* shim for freestanding builds (mocor recovery): a bump allocator, free() does nothing */
#ifndef STDLIB_H_SHIM
#define STDLIB_H_SHIM
#include <stddef.h>
void *malloc(size_t n);
void free(void *p);
#endif
