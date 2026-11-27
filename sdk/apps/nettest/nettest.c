/* Network test (API v4): checks every step of the network path on the phone and shows what happened.
 *   centre key   start (again)
 * Steps: mobile data on (api->net_start, SDK_EV_NET) -> look up example.com (sdk_dns.h, UDP to 8.8.8.8 /
 * 1.1.1.1) -> TCP connect to port 80 -> send an HTTP/1.0 GET -> read the reply; then the same over TLS:
 * TCP to port 443 -> TLS handshake (api->tls_*) -> GET -> show the first bytes of the HTTPS reply.
 * Every step is logged with its time and the raw result, so a failure says where and why. */
#include "sdk.h"
#include "sdk_text.h"
#include "sdk_dns.h"

#define HOST "example.com"
#define LINES 8
#define LINE_LEN 40
#define REPLY_MAX 700
#define STEP_TIMEOUT 30000u

enum { IDLE, WAIT_NET, DNS, CONNECTING, HANDSHAKE, SENDING, RECEIVING, DONE, FAILED };

struct t {
	const struct sdk_api *api;
	int step;
	u32 t0, step_at;
	struct sdk_dns dns;
	int sock, tls, secure;
	u32 ip, hs_at;
	u32 got;
	char reply[REPLY_MAX + 1];
	char buf[256];			/* receive buffer (in the heap: apps run on the UI task's stack) */
	char log[LINES][LINE_LEN];
	u32 nlog;
};

static void put(char *b, u32 *n, const char *s) { while (*s && *n < LINE_LEN - 1) b[(*n)++] = *s++; }
static void put_dec(char *b, u32 *n, int v)
{
	char d[12];
	int i = 0;
	u32 u = v < 0 ? (u32)-v : (u32)v;
	if (v < 0) put(b, n, "-");
	do d[i++] = (char)('0' + u % 10); while (u /= 10);
	while (i && *n < LINE_LEN - 1) b[(*n)++] = d[--i];
}

/* add a log line: "<seconds>.<tenths> text [value]" */
static void logv(struct t *t, const char *text, int has_v, int v)
{
	char *b;
	u32 n = 0, ms = t->api->ticks() - t->t0;
	if (t->nlog == LINES) {			/* scroll */
		u32 i, j;
		for (i = 1; i < LINES; i++) for (j = 0; j < LINE_LEN; j++) t->log[i - 1][j] = t->log[i][j];
		t->nlog--;
	}
	b = t->log[t->nlog++];
	put_dec(b, &n, (int)(ms / 1000));
	put(b, &n, ".");
	put_dec(b, &n, (int)(ms / 100 % 10));
	put(b, &n, "s ");
	put(b, &n, text);
	if (has_v) { put(b, &n, " "); put_dec(b, &n, v); }
	b[n] = 0;
}
#define LOG(t, s) logv(t, s, 0, 0)
#define LOGV(t, s, v) logv(t, s, 1, v)

static void ip_line(struct t *t, u32 ip)
{
	char *b;
	u32 n = 0;
	LOG(t, "");
	b = t->log[t->nlog - 1];
	while (b[n]) n++;
	put(b, &n, HOST " = ");
	put_dec(b, &n, (int)(ip >> 24)); put(b, &n, ".");
	put_dec(b, &n, (int)(ip >> 16 & 255)); put(b, &n, ".");
	put_dec(b, &n, (int)(ip >> 8 & 255)); put(b, &n, ".");
	put_dec(b, &n, (int)(ip & 255));
	b[n] = 0;
}

static void fail(struct t *t, const char *what, int v)
{
	LOGV(t, what, v);
	if (t->tls > 0) { t->api->tls_close(t->tls); t->tls = 0; }
	if (t->sock > 0) { t->api->sock_close(t->sock); t->sock = 0; }
	sdk_dns_cancel(t->api, &t->dns);
	t->step = FAILED;
}

static void go(struct t *t, int step) { t->step = step; t->step_at = t->api->ticks(); }

__attribute__((noinline)) static void start(struct t *t)
{
	int r;
	t->nlog = 0;
	t->got = 0;
	t->reply[0] = 0;
	t->sock = 0;
	t->tls = 0;
	t->secure = 0;
	t->t0 = t->api->ticks();
	r = t->api->net_start();
	LOGV(t, "net_start", r);
	if (r) { fail(t, "data could not be started", r); return; }
	go(t, WAIT_NET);
	if (t->api->net_state() == SDK_NET_UP) {	/* already on */
		LOG(t, "data already on");
		r = sdk_dns_start(t->api, &t->dns, HOST);
		if (r) fail(t, "dns start", r); else go(t, DNS);
	}
}

__attribute__((noinline)) static void net_event(struct t *t, u32 state)
{
	switch (state) {
	case SDK_NET_UP: LOG(t, "data on"); break;
	case SDK_NET_FAILED: LOG(t, "data failed"); break;
	case SDK_NET_OFF: LOG(t, "data off"); break;
	default: LOGV(t, "net state", (int)state); break;
	}
	if (t->step == WAIT_NET) {
		if (state == SDK_NET_UP) {
			int r = sdk_dns_start(t->api, &t->dns, HOST);
			LOGV(t, "dns query sent", r);
			if (r) fail(t, "dns start failed", r); else go(t, DNS);
		} else if (state != SDK_NET_STARTING) {
			fail(t, "no data connection", (int)state);
		}
	} else if (state != SDK_NET_UP && t->step != IDLE && t->step != DONE && t->step != FAILED) {
		fail(t, "connection lost", (int)state);
	}
}

static void connect_to(struct t *t, u32 port)
{
	int r;
	t->sock = t->api->sock_open(SDK_SOCK_TCP);
	LOGV(t, "tcp socket", t->sock);
	if (t->sock <= 0) { fail(t, "no socket", t->sock); return; }
	r = t->api->sock_connect(t->sock, t->ip, port);
	LOGV(t, "connect, port", (int)port);
	if (r < 0) { fail(t, "connect failed", r); return; }
	go(t, CONNECTING);
}

__attribute__((noinline)) static void step(struct t *t)
{
	const struct sdk_api *api = t->api;
	int r;
	if (t->step != IDLE && t->step != DONE && t->step != FAILED && api->ticks() - t->step_at > STEP_TIMEOUT) {
		fail(t, "timed out in step", t->step);
		return;
	}
	switch (t->step) {
	case DNS:
		r = sdk_dns_poll(api, &t->dns);
		if (r == 0) return;
		if (r < 0) { fail(t, "dns failed", r); return; }
		t->ip = t->dns.ip;
		ip_line(t, t->ip);
		connect_to(t, 80);
		return;
	case CONNECTING:
		r = api->sock_status(t->sock);
		if (r == 0) return;
		if (r < 0) { fail(t, "connect failed", r); return; }
		if (!t->secure) { LOG(t, "connected"); go(t, SENDING); return; }
		t->tls = api->tls_open(t->sock, HOST, SDK_TLS_NO_VERIFY);
		LOGV(t, "connected, tls_open", t->tls);
		if (t->tls <= 0) { fail(t, "tls_open failed", t->tls); return; }
		t->hs_at = api->ticks();
		go(t, HANDSHAKE);
		return;
	case HANDSHAKE:
		r = api->tls_handshake(t->tls);
		if (r == 0) return;
		if (r < 0) { fail(t, "tls handshake failed", r); return; }
		LOGV(t, "tls handshake ok, ms", (int)(api->ticks() - t->hs_at));
		go(t, SENDING);
		return;
	case SENDING: {
		static const char req[] = "GET / HTTP/1.0\r\nHost: " HOST "\r\nUser-Agent: nokia235-sdk\r\n\r\n";
		r = t->secure ? api->tls_send(t->tls, req, sizeof(req) - 1) : api->sock_send(t->sock, req, sizeof(req) - 1);
		if (r == SDK_EAGAIN) return;
		LOGV(t, "sent", r);
		if (r != (int)sizeof(req) - 1) { fail(t, "send failed", r); return; }
		go(t, RECEIVING);
		return;
	}
	case RECEIVING: {
		char *buf = t->buf;
		int i;
		r = t->secure ? api->tls_recv(t->tls, buf, sizeof(t->buf)) : api->sock_recv(t->sock, buf, sizeof(t->buf));
		if (r == SDK_EAGAIN) return;
		if (r < 0) { fail(t, "recv failed", r); return; }
		if (r == 0) {
			LOGV(t, "closed, bytes", (int)t->got);
			if (t->tls > 0) { api->tls_close(t->tls); t->tls = 0; }
			api->sock_close(t->sock);
			t->sock = 0;
			if (t->secure) { t->step = DONE; return; }
			t->secure = 1;			/* now the same over TLS */
			t->got = 0;
			LOG(t, "-- https --");
			connect_to(t, 443);
			return;
		}
		if (t->got == 0) LOG(t, "first data");
		for (i = 0; i < r; i++) {
			if (t->got + (u32)i < REPLY_MAX) t->reply[t->got + (u32)i] = buf[i];
		}
		t->got += (u32)r;
		t->reply[t->got < REPLY_MAX ? t->got : REPLY_MAX] = 0;
		go(t, RECEIVING);		/* the timeout counts from the last data */
		return;
	}
	default:
		return;
	}
}

static void text_line(const struct sdk_api *api, const struct sdk_rect *c, int y, const char *s, u32 n, u16 colour, u32 size)
{
	u16 w[64];
	u32 i;
	struct sdk_rect r = { (short)(c->left + 4), (short)(c->top + y), (short)(c->right - 2), (short)(c->top + y + size + 4) };
	if (n > 64) n = 64;
	for (i = 0; i < n; i++) w[i] = (u8)s[i] >= 32 ? (u8)s[i] : ' ';
	if (n) api->text(&r, w, n, colour, size);
}

__attribute__((noinline)) static void paint(struct t *t)
{
	const struct sdk_api *api = t->api;
	struct sdk_rect c, r;
	u32 i, y;
	const char *p;
	api->client(&c);
	r = c;
	r.bottom = (short)(c.top + 21);
	api->fill(&r, SDK_RGB(20, 40, 70));
	{
		static const char title[] = "Network test - centre: start";
		text_line(api, &c, 2, title, sizeof(title) - 1, SDK_RGB(255, 255, 255), 15);
	}
	for (i = 0; i < t->nlog; i++) {
		u32 n = 0;
		while (t->log[i][n]) n++;
		text_line(api, &c, 24 + (int)i * 17, t->log[i], n,
		          t->step == FAILED && i == t->nlog - 1 ? SDK_RGB(255, 110, 110) : SDK_RGB(200, 230, 255), 13);
	}
	/* the reply, line by line (cut at the right edge) */
	y = 24 + LINES * 17 + 4;
	r.left = c.left; r.right = c.right; r.top = (short)(c.top + y - 2); r.bottom = (short)(r.top);
	api->fill(&r, SDK_RGB(60, 60, 60));
	p = t->reply;
	while (*p && c.top + (int)y + 14 <= c.bottom) {
		const char *e = p;
		while (*e && *e != '\n') e++;
		text_line(api, &c, (int)y, p, (u32)(e - p), SDK_RGB(255, 230, 150), 12);
		y += 14;
		p = *e ? e + 1 : e;
	}
}

static int handler(void *ctx, u32 ev, u32 arg)
{
	struct t *t = ctx;
	switch (ev) {
	case SDK_EV_PAINT: paint(t); return 1;
	case SDK_EV_TIMER: {
		int before = t->step;
		u32 nlog = t->nlog, got = t->got;
		step(t);
		if (t->step != before || t->nlog != nlog || t->got != got) t->api->redraw();
		return 1;
	}
	case SDK_EV_NET: net_event(t, arg); t->api->redraw(); return 1;
	case SDK_EV_KEY:
		if (SDK_KEY_CODE(arg) == SDK_KEY_CENTRE && SDK_KEY_KIND(arg) == SDK_KEY_PRESS) {
			if (t->step == IDLE || t->step == DONE || t->step == FAILED) start(t);
			t->api->redraw();
			return 1;
		}
		return 0;
	case SDK_EV_CLOSE:
		sdk_dns_cancel(t->api, &t->dns);		/* sockets and TLS are closed by the loader */
		t->api->free(t);
		return 1;
	}
	return 0;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	struct t *t;
	u32 i;
	(void)win_id; (void)text_ctrl_id;
	if (api->version < 4) return 1;
	t = api->alloc(sizeof(*t));
	if (!t) return 2;
	for (i = 0; i < sizeof(*t); i++) ((u8 *)t)[i] = 0;
	t->api = api;
	t->step = IDLE;
	t->t0 = api->ticks();
	LOG(t, "press the centre key to start");
	api->set_handler(handler, t);
	api->timer(100);
	return 0;
}
