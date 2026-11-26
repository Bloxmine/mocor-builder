/* shim: what fpdoom's sdio.c needs from its syscode.h, provided by recovery/hw.c */
#ifndef SYSCODE_H
#define SYSCODE_H
#include <stdint.h>
uint32_t adi_read(uint32_t addr);
void adi_write(uint32_t addr, uint32_t val);
uint32_t sys_timer_ms(void);
void sys_wait_ms(uint32_t delay);
/* MMU and caches are off in mocor recovery: nothing to clean */
#define clean_invalidate_dcache_range(a, b) ((void)(a), (void)(b))
#endif
