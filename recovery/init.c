/* mocor recovery: the clock/PMU/ADI setup fpdoom's sdboot runs before using the SD card
 * (fpdoom ums9117/init_t117.h, copied unmodified to fp/). sdboot runs it in exactly this situation
 * (after boot0) when started from the boot menu, and the SD controller needs it. */
#include "fp/common.h"
#include "fp/syscode.h"
#include "fp/init_t117.h"

void chip_init(void) { init_t117(); }
