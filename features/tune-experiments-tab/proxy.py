"""Preview jetable : sert preview.html et exp.js, relaie le reste vers le vrai dashboard (base de démo)."""
import http.server, sys, urllib.request, pathlib
HERE = pathlib.Path(__file__).parent
UP = "http://127.0.0.1:7871"
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        path = self.path.split("?")[0]
        local = {"/": "preview.html", "/exp.js": "exp.js"}.get(path)
        if local:
            body = (HERE / local).read_bytes(); ctype = "text/html" if local.endswith("html") else "text/javascript"
            self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8"); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body); return
        try:
            with urllib.request.urlopen(UP + self.path) as r:
                body = r.read(); self.send_response(r.status)
                self.send_header("Content-Type", r.headers.get("Content-Type", "application/octet-stream")); self.end_headers(); self.wfile.write(body)
        except urllib.error.HTTPError as e:
            self.send_response(e.code); self.end_headers(); self.wfile.write(e.read())
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
