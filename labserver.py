"""Memory-lab site server.

    python labserver.py <site_dir> <port>
    python labserver.py              (hosted: LAB_SITE=sites/s01-shop, PORT from the platform)

A site folder holds:
  public/            static files (index.html and other *.html, assets/*.js, assets/*.css)
  api.py (optional)  def handle(method, path, query, body, flags, session) -> (status, obj[, opts])
                     for every request under /api/ ; obj is JSON-encoded. opts (optional) may hold
                     {"headers": {...}} to add response headers, or {"page": "login"} to answer with
                     that HTML page of the site instead of JSON.
  state.json         {"build": "b1", "flags": ["A", "B"]}   (re-read on every request)

"Deploying" a site = writing a new state.json, or (hosted) setting the env vars LAB_FLAGS ("ABC", "BCD",
"-" for none) and LAB_BUILD ("b2"); when set they win over state.json. The build id renames every local
script and stylesheet address in served HTML (/assets/app.js -> /assets/app.b1-3f2a.js),
the way a bundler renames files on each build, so the engine sees a new build mark.
The active flags reach the page as window.__cfg.f (opaque letters) and reach api.py.
"""
import hashlib, json, os, re, sys, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import importlib.util

SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.environ["LAB_SITE"])
PORT = int(sys.argv[2] if len(sys.argv) > 2 else os.environ.get("PORT", "8080"))
HOST = os.environ.get("LAB_HOST") or ("0.0.0.0" if len(sys.argv) <= 2 else "127.0.0.1")
PUB = os.path.join(SITE, "public")
TYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css",
         ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}
_api = None
if os.path.exists(os.path.join(SITE, "api.py")):
    spec = importlib.util.spec_from_file_location("site_api", os.path.join(SITE, "api.py"))
    _api = importlib.util.module_from_spec(spec); spec.loader.exec_module(_api)
SESSIONS: dict = {}


def state():
    try:
        st = json.load(open(os.path.join(SITE, "state.json")))
    except Exception:
        st = {"build": "b0", "flags": []}
    if os.environ.get("LAB_FLAGS") is not None:
        st["flags"] = [c for c in os.environ["LAB_FLAGS"].upper() if c.isalpha()]
    if os.environ.get("LAB_BUILD"):
        st["build"] = os.environ["LAB_BUILD"]
    return st


def tag(build):
    return build + "-" + hashlib.sha1(build.encode()).hexdigest()[:6]


ASSET_RE = re.compile(r'((?:src|href)=")(/assets/[^"?#]+?)(\.(?:js|css))"')
HASHED_RE = re.compile(r"^(/assets/.+?)\.[a-z0-9]+-[0-9a-f]{6}(\.(?:js|css))$")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype, extra=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _session(self):
        ck = self.headers.get("Cookie") or ""
        m = re.search(r"labsid=([0-9a-f]+)", ck)
        if m and m.group(1) in SESSIONS:
            return m.group(1), SESSIONS[m.group(1)], False
        sid = os.urandom(8).hex(); SESSIONS[sid] = {}
        return sid, SESSIONS[sid], True

    def _handle(self, method):
        st = state(); flags = set(st.get("flags", [])); build = st.get("build", "b0")
        u = urllib.parse.urlsplit(self.path); path = urllib.parse.unquote(u.path)
        query = dict(urllib.parse.parse_qsl(u.query))
        if path.startswith("/api/"):
            if not _api:
                return self._send(404, '{"error":"not found"}', TYPES[".json"])
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            try:
                body = json.loads(raw) if raw else {}
            except Exception:
                body = dict(urllib.parse.parse_qsl(raw.decode()))
            sid, sess, new = self._session()
            res = _api.handle(method, path, query, body, flags, sess)
            code, obj = res[0], res[1]
            opts = res[2] if len(res) > 2 else {}  # optional 3rd item: {"page": "login"} or {"headers": {...}}
            extra = {"Set-Cookie": f"labsid={sid}; Path=/; HttpOnly"} if new else {}
            extra.update(opts.get("headers", {}))
            if opts.get("page"):  # answer an API address with one of the site's own HTML pages
                with open(os.path.join(PUB, opts["page"] + ".html")) as f:
                    page_html = f.read()
                return self._send(code, self._html(page_html, build, flags), TYPES[".html"], extra)
            return self._send(code, json.dumps(obj), TYPES[".json"], extra or None)
        m = HASHED_RE.match(path)
        if m:
            path = m.group(1) + m.group(2)
        if path.endswith("/"):
            path += "index.html"
        fp = os.path.normpath(os.path.join(PUB, path.lstrip("/")))
        if not fp.startswith(PUB):
            return self._send(403, "forbidden", "text/plain")
        if not os.path.isfile(fp) and os.path.isfile(fp + ".html"):
            fp += ".html"
        if not os.path.isfile(fp):
            nf = os.path.join(PUB, "404.html")
            body = open(nf).read() if os.path.isfile(nf) else "<h1>Page not found</h1>"
            return self._send(404, self._html(body, build, flags), TYPES[".html"])
        ext = os.path.splitext(fp)[1]
        data = open(fp, "rb").read()
        if ext == ".html":
            return self._send(200, self._html(data.decode(), build, flags), TYPES[ext])
        return self._send(200, data, TYPES.get(ext, "application/octet-stream"))

    def _html(self, html, build, flags):
        t = tag(build)
        html = ASSET_RE.sub(lambda m: f'{m.group(1)}{m.group(2)}.{t}{m.group(3)}"', html)
        cfg = "<script>window.__cfg=" + json.dumps({"f": sorted(flags), "v": build}) + "</script>"
        return html.replace("<head>", "<head>" + cfg, 1) if "<head>" in html else cfg + html

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


if __name__ == "__main__":
    print(f"lab site {SITE} on {HOST}:{PORT} {state()}", flush=True)
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
