/* Which app each launcher opens (App manager v0.8). tools/build_mmi_mods.py generates this file from the
 * Mods tab's choices; this checked-in default has none, so every launcher opens the App manager.
 * Launcher k is the Thumb function at 0x88c00100 + 4 * k; a main-menu row whose handler points there
 * opens the app named here directly. Names are 8.3 file names in E:\APPS\. */
#define LAUNCHERS 8
static const u16 launch_names[LAUNCHERS][13] = { { 0 } };
