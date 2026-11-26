@ Payload entry (ARM). boot0 loads the payload blocks to 0x80100000 and jumps to 0x80100200 with the
@ MMU and caches off (boot0 0xbd94). This copies the embedded program (a boot-ROM style image: DHTB header
@ + code, linked for IRAM 0x6200) to 0x6200 and starts it at 0x6400 - the same place and the same way the
@ boot ROM starts boot0, FDL1 or fpdoom's SD-card bootloader.
@ Layout: 0x200 this code, 0x3fc image length (bytes), 0x400 the image.

	.syntax unified
	.arm
	.text
	.global reloc
reloc:
	adr	r0, image
	ldr	r2, [r0, #-4]		@ length
	mov	r1, #0x6200
1:	ldr	r3, [r0], #4
	str	r3, [r1], #4
	subs	r2, r2, #4
	bgt	1b
	mov	r0, #0
	mcr	p15, 0, r0, c7, c5, 0	@ invalidate the I-cache (it is off; harmless)
	dsb
	isb
	mov	r0, #0x6400
	bx	r0			@ ARM entry, like the boot ROM

	.org	reloc + 0x1fc
length:	.word	0			@ patched by tools/boot_payload.py
image:
