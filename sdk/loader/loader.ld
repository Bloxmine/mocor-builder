/* Linked where the code is placed: partition offset 0xc00000 of the MMI app partition, i.e. NAND
   block 413, which the MMI's 16 MiB virtual window maps at 0x88c00000. */
ENTRY(menu_entry)
SECTIONS {
	. = 0x88c00000;
	.text : {
		KEEP(*(.entry))
		. = 0x88c00100;		/* launchers (menu rows point at them) */
		KEEP(*(.launch))
		*(.text .text.*)
		*(.rodata .rodata.*)
	}
	/* nothing writable: the code is paged in from flash */
	.data : { *(.data .data.* .bss .bss.* COMMON) }
	/DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
