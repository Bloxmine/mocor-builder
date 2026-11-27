/* Name lookups for SDK apps (API v3), header only: a small DNS client over UDP that never blocks.
 *
 * The firmware's own lookup (sci_gethostbyname_ext, 0x88097742) waits on the caller's task until the
 * answer or a timeout arrives, which would freeze the phone's UI; this one sends a query and is polled
 * from the app's timer instead.
 *
 *   struct sdk_dns d;
 *   sdk_dns_start(api, &d, "example.com");     after SDK_EV_NET reported SDK_NET_UP
 *   ... in SDK_EV_TIMER:
 *   int r = sdk_dns_poll(api, &d);              1: d.ip is the address, 0: still waiting, < 0: failed
 *
 * sdk_dns_start returns 0, or the failing call's result: sock_open's (-1..-4) or sendto's (-5 and below;
 * a short send gives -1000).
 *
 * Queries go to public resolvers (8.8.8.8, then 1.1.1.1 on a retry), every 1.5 s, four tries. A name that
 * is already a dotted IPv4 address is answered straight away. Uses one socket while it runs.
 */
#ifndef SDK_DNS_H
#define SDK_DNS_H
#include "sdk.h"

struct sdk_dns {
	int sock;
	u16 id;
	u8 tries, done;
	u32 ip, sent_at;
	char name[64];
};

#define SDK_DNS_TRY_MS 1500u
#define SDK_DNS_TRIES 4u

/* "a.b.c.d" -> 1 and *ip, else 0 */
static inline int sdk_parse_ip(const char *s, u32 *ip)
{
	u32 v = 0, part = 0, dots = 0, digits = 0;
	for (;; s++) {
		if (*s >= '0' && *s <= '9') {
			part = part * 10 + (u32)(*s - '0');
			if (part > 255 || ++digits > 3) return 0;
		} else if ((*s == '.' || !*s) && digits) {
			v = v << 8 | part;
			part = digits = 0;
			if (!*s) break;
			if (++dots > 3) return 0;
		} else {
			return 0;
		}
	}
	if (dots != 3) return 0;
	*ip = v;
	return 1;
}

/* not inlined: its 300-byte query buffer must not add to the poll's 512-byte one on the UI task's stack */
__attribute__((noinline)) static int sdk_dns__send(const struct sdk_api *api, struct sdk_dns *d)
{
	u8 q[300];
	u32 n = 12, i = 0, len;
	const char *p = d->name;
	for (len = 0; len < 12; len++) q[len] = 0;
	q[0] = (u8)(d->id >> 8); q[1] = (u8)d->id;
	q[2] = 0x01;				/* recursion desired */
	q[5] = 1;				/* one question */
	while (*p) {				/* labels */
		const char *e = p;
		while (*e && *e != '.') e++;
		len = (u32)(e - p);
		if (!len || len > 63 || n + len + 2 > sizeof(q) - 5) return -1;
		q[n++] = (u8)len;
		for (i = 0; i < len; i++) q[n++] = (u8)p[i];
		p = *e ? e + 1 : e;
	}
	q[n++] = 0;
	q[n++] = 0; q[n++] = 1;			/* type A */
	q[n++] = 0; q[n++] = 1;			/* class IN */
	d->sent_at = api->ticks();
	i = (u32)api->sock_sendto(d->sock, q, n, (d->tries & 1) ? SDK_IP(1, 1, 1, 1) : SDK_IP(8, 8, 8, 8), 53);
	return (int)i == (int)n ? 0 : (int)i < 0 ? (int)i : -1000;
}

static inline int sdk_dns_start(const struct sdk_api *api, struct sdk_dns *d, const char *name)
{
	u32 i;
	for (i = 0; i < sizeof(d->name) - 1 && name[i]; i++) d->name[i] = name[i];
	d->name[i] = 0;
	d->tries = 0;
	d->done = 0;
	d->ip = 0;
	d->sock = 0;
	if (sdk_parse_ip(d->name, &d->ip)) { d->done = 1; return 0; }
	d->id = (u16)(api->ticks() * 2654435761u >> 16);
	d->sock = api->sock_open(SDK_SOCK_UDP);
	if (d->sock <= 0) { int e = d->sock ? d->sock : -1; d->sock = 0; return e; }
	if ((i = (u32)sdk_dns__send(api, d)) != 0) { api->sock_close(d->sock); d->sock = 0; return (int)i; }
	return 0;
}

static inline void sdk_dns_cancel(const struct sdk_api *api, struct sdk_dns *d)
{
	if (d->sock > 0) api->sock_close(d->sock);
	d->sock = 0;
}

/* skip a (possibly compressed) name; returns the offset after it, or 0 */
static inline u32 sdk_dns__skip(const u8 *m, u32 n, u32 o)
{
	while (o < n) {
		if (m[o] == 0) return o + 1;
		if ((m[o] & 0xc0) == 0xc0) return o + 2 <= n ? o + 2 : 0;
		o += (u32)m[o] + 1;
	}
	return 0;
}

static inline int sdk_dns_poll(const struct sdk_api *api, struct sdk_dns *d)
{
	u8 m[512];
	int r;
	u32 n, o, an, i;
	if (d->done) return 1;
	if (d->sock <= 0) return -1;
	r = api->sock_recvfrom(d->sock, m, sizeof(m), 0, 0);
	if (r == SDK_EAGAIN) {
		if (api->ticks() - d->sent_at < SDK_DNS_TRY_MS) return 0;
		if (++d->tries >= SDK_DNS_TRIES) { sdk_dns_cancel(api, d); return -2; }	/* timed out */
		if ((r = sdk_dns__send(api, d)) != 0) { sdk_dns_cancel(api, d); return r; }
		return 0;
	}
	if (r < 12) return r < 0 ? (sdk_dns_cancel(api, d), r) : 0;
	n = (u32)r;
	if ((u32)(m[0] << 8 | m[1]) != d->id) return 0;		/* not our answer */
	if ((m[3] & 0x0f) != 0) { sdk_dns_cancel(api, d); return -3; }	/* no such name etc. */
	an = (u32)(m[6] << 8 | m[7]);
	o = sdk_dns__skip(m, n, 12);			/* the question */
	if (!o || o + 4 > n) { sdk_dns_cancel(api, d); return -4; }
	o += 4;
	for (i = 0; i < an; i++) {
		u32 type, rdlen;
		o = sdk_dns__skip(m, n, o);
		if (!o || o + 10 > n) break;
		type = (u32)(m[o] << 8 | m[o + 1]);
		rdlen = (u32)(m[o + 8] << 8 | m[o + 9]);
		o += 10;
		if (o + rdlen > n) break;
		if (type == 1 && rdlen == 4) {
			d->ip = (u32)m[o] << 24 | (u32)m[o + 1] << 16 | (u32)m[o + 2] << 8 | m[o + 3];
			d->done = 1;
			sdk_dns_cancel(api, d);
			return 1;
		}
		o += rdlen;
	}
	sdk_dns_cancel(api, d);
	return -4;					/* no IPv4 address in the answer */
}

#endif
