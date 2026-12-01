#!/usr/bin/env python3
"""
gaky-shop.py — act as an external CUSTOMER shopping on the GAKY storefront (web.gaky.eu). Driven by
the GHOSTS "External Web" timeline so clients genuinely browse, search, view products, (sometimes)
register/login, add to cart, CHECK OUT (place a real order), leave a review, and open a support
ticket — exercising as many storefront features as possible. One run = one realistic session.

Stdlib only (urllib + cookiejar for the session cart). Self-signed TLS via the proxy is accepted.
  gaky-shop.py "<Full Name>" "<email>" [source_ip]
Config: /opt/gaky/extworld.conf  WEB_URL (default https://web.gaky.eu)
"""
import sys, os, ssl, random, time, re, json
import urllib.request, urllib.parse, http.cookiejar

def conf(key, default):
    try:
        for ln in open("/opt/gaky/extworld.conf"):
            if ln.strip().startswith(key + "="):
                return ln.split("=", 1)[1].strip()
    except Exception:
        pass
    return default

BASE = conf("WEB_URL", "https://web.gaky.eu").rstrip("/")
NAME = sys.argv[1] if len(sys.argv) > 1 else "Jane Customer"
EMAIL = sys.argv[2] if len(sys.argv) > 2 else "jane@example.com"
UAS = [
 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36",
 "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
 "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
 "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E216",
]
UA = random.choice(UAS)
SEARCH_TERMS = ["desk", "oak", "chair", "ergonomic", "table", "cabinet", "meeting", "office",
                "shelf", "sofa", "standing", "conference", "storage", "lamp"]
SRC_IP = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] not in ("", "-") else None
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
cj = http.cookiejar.CookieJar()
import http.client
# When a source IP is given, this visitor appears to GAKY from that (rotating) public IP. The IP is a
# /32 alias on the box and the router routes it back; falls back to the default egress if bind fails.
def _bind_ok(ip):
    try:
        s = socket_mod.socket(); s.bind((ip, 0)); s.close(); return True
    except Exception:
        return False
import socket as socket_mod
handlers = [urllib.request.HTTPCookieProcessor(cj)]
if SRC_IP and _bind_ok(SRC_IP):
    class _HConn(http.client.HTTPConnection):
        def __init__(self, *a, **k): k["source_address"] = (SRC_IP, 0); super().__init__(*a, **k)
    class _HSConn(http.client.HTTPSConnection):
        def __init__(self, *a, **k): k["source_address"] = (SRC_IP, 0); k["context"] = ctx; super().__init__(*a, **k)
    class _H(urllib.request.HTTPHandler):
        def http_open(self, req): return self.do_open(_HConn, req)
    class _HS(urllib.request.HTTPSHandler):
        def https_open(self, req): return self.do_open(_HSConn, req)
    handlers += [_H(), _HS(context=ctx)]
else:
    SRC_IP = None
    handlers += [urllib.request.HTTPSHandler(context=ctx)]
opener = urllib.request.build_opener(*handlers)
opener.addheaders = [("User-Agent", UA), ("Accept", "text/html,application/xhtml+xml")]
log = []

def get(path):
    try:
        r = opener.open(BASE + path, timeout=20); b = r.read().decode("utf-8", "replace")
        log.append(f"GET {path} {r.status}"); return b
    except Exception as e:
        log.append(f"GET {path} ERR {str(e)[:40]}"); return ""

def post(path, data, follow="?"):
    try:
        enc = urllib.parse.urlencode(data).encode()
        r = opener.open(urllib.request.Request(BASE + path, data=enc), timeout=20)
        log.append(f"POST {path} {r.status}"); return r.geturl(), r.read().decode("utf-8", "replace")
    except Exception as e:
        log.append(f"POST {path} ERR {str(e)[:40]}"); return "", ""

def pause():
    time.sleep(random.uniform(0.4, 2.2))

# 1) land + browse the catalogue
get("/"); pause()
html = get("/products"); pause()
pids = sorted(set(int(x) for x in re.findall(r"/product/(\d+)", html)))
if not pids:
    pids = list(range(1, 21))

# 2) search (reflected/SQLi surface — benign queries)
for _ in range(random.randint(1, 3)):
    get("/search?q=" + urllib.parse.quote(random.choice(SEARCH_TERMS))); pause()

# 3) view a few products
viewed = random.sample(pids, min(len(pids), random.randint(2, 4)))
for pid in viewed:
    get(f"/product/{pid}"); pause()

# 4) ~35% create an account + log in (otherwise shop as guest)
logged_in = False
if random.random() < 0.35:
    uname = re.sub(r"[^a-z0-9]", "", EMAIL.split("@")[0].lower()) + str(random.randint(1, 999))
    pw = "Cust!" + str(random.randint(1000, 9999))
    post("/register", {"username": uname, "password": pw, "email": EMAIL}); pause()
    u, _ = post("/login", {"username": uname, "password": pw}); logged_in = True; pause()

# 5) REALISTIC FUNNEL: most visitors just browse; ~65% add to a cart; of those ~45% actually buy
#    (so only ~30% of sessions place an order, the rest are browse/abandoned-cart — like a real shop)
added = False
if random.random() < 0.65:
    for pid in random.sample(viewed or pids, min(len(viewed or pids), random.randint(1, 3))):
        post("/cart/add", {"pid": str(pid), "qty": str(random.randint(1, 4))}); pause()
        added = True
    get("/cart"); pause()

# 6) ~25% leave a product review
if viewed and random.random() < 0.25:
    pid = random.choice(viewed)
    post(f"/product/{pid}/review",
         {"author": NAME, "body": random.choice([
            "Great quality, exactly as described.", "Delivery was quick, very happy.",
            "Good value for a bulk office order.", "Solid build, would order again."])})
    pause()

# 7) CHECK OUT — only ~45% of carts convert (abandoned-cart behavior otherwise)
if added and random.random() < 0.45:
    ship = f"{NAME}, {random.randint(1,300)} {random.choice(['Main St','Rue du Commerce','Industrieweg','Via Roma'])}, {random.choice(['Brussels','Stockholm','Rome','Helsinki','Berlin'])}"
    loc, _ = post("/checkout", {"ship_to": ship})
    m = re.search(r"/order/(\d+)", loc or "")
    if m:
        get(f"/order/{m.group(1)}"); log.append(f"ORDER {m.group(1)} placed")
else:
    log.append("no purchase (browse/abandoned cart)")

# 8) ~15% open a support ticket (contact)
if random.random() < 0.15:
    post("/tickets/new", {"subject": f"Order query from {NAME}",
                          "body": "Could you confirm the lead time and delivery date for my recent order? Thanks."})
    pause()

# 9) account page if logged in
if logged_in and random.random() < 0.6:
    get("/account")

print(f"shop session as {NAME} <{EMAIL}> src={SRC_IP or 'default'} @ {BASE} :: " + " | ".join(log))
