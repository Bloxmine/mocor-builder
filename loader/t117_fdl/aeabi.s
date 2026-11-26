@ Unaligned access helpers that clang emits with -mno-unaligned-access.
@ The NDK provides these via its runtime library; a bare-metal clang
@ build has none, so implement them with byte loads/stores.
@ Kept in assembly so LTO can't drop them before the calls are generated.

	.syntax unified
	.thumb

	.section .text.__aeabi_uread4, "ax", %progbits
	.global __aeabi_uread4
	.type __aeabi_uread4, %function
	.thumb_func
@ int __aeabi_uread4(void *addr)
__aeabi_uread4:
	ldrb r1, [r0]
	ldrb r2, [r0, #1]
	ldrb r3, [r0, #2]
	ldrb r0, [r0, #3]
	orr r1, r1, r2, lsl #8
	orr r1, r1, r3, lsl #16
	orr r0, r1, r0, lsl #24
	bx lr
	.size __aeabi_uread4, . - __aeabi_uread4

	.section .text.__aeabi_uwrite4, "ax", %progbits
	.global __aeabi_uwrite4
	.type __aeabi_uwrite4, %function
	.thumb_func
@ int __aeabi_uwrite4(int value, void *addr)
__aeabi_uwrite4:
	strb r0, [r1]
	lsr r2, r0, #8
	strb r2, [r1, #1]
	lsr r2, r0, #16
	strb r2, [r1, #2]
	lsr r2, r0, #24
	strb r2, [r1, #3]
	bx lr
	.size __aeabi_uwrite4, . - __aeabi_uwrite4
