/* mocor recovery: linked where boot0 (and the FDL1 over USB) load it */
ENTRY(_start)
SECTIONS {
	. = 0x80100000;
	.text : {
		KEEP(*(.head))
		*(.text .text.*)
		*(.rodata .rodata.*)
		*(.data .data.*)
		. = ALIGN(16);
		_image_end = .;
	}
	/* outside the loaded image: the build appends data blobs right after _image_end */
	.bss 0x80400000 (NOLOAD) : {
		_bss_start = .;
		*(.bss .bss.* COMMON)
		. = ALIGN(4);
		_bss_end = .;
	}
	/DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
