# Virtu OS server: serves the web UI and a small JSON API over HTTP.
# Only the host runs this file. Everyone else just opens the address in a browser.
import json
import os
import secrets
import socket
import time
from hmac import compare_digest
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.realpath(os.path.join(ROOT, "server_storage"))
UI_FILE = os.path.join(ROOT, "web", "index.html")
os.makedirs(BASE_DIR, exist_ok=True)

PORT = int(os.environ.get("VIRTU_PORT", 8200))
PASSWORD = os.environ.get("VIRTU_PASSWORD") or secrets.token_urlsafe(9)
MAX_UPLOAD = 2 * 1024 ** 3
CHUNK = 64 * 1024
SESSIONS = set()


def safe_path(rel):
    """Resolve a user path inside BASE_DIR or raise PermissionError."""
    full = os.path.realpath(os.path.join(BASE_DIR, (rel or "").lstrip("/")))
    try:
        ok = os.path.commonpath([full, BASE_DIR]) == BASE_DIR
    except ValueError:
        ok = False
    if not ok:
        raise PermissionError("Access denied.")
    return full


def clean_name(name):
    name = os.path.basename((name or "").replace("\\", "/"))
    if name in ("", ".", ".."):
        raise ValueError("Invalid name.")
    return name


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "VirtuOS"

    def log_message(self, fmt, *args):
        print(f"[{self.client_address[0]}] {fmt % args}")

    def send_json(self, code, obj, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def authed(self):
        morsel = SimpleCookie(self.headers.get("Cookie", "")).get("virtu_session")
        return bool(morsel) and morsel.value in SESSIONS

    def query(self):
        u = urlparse(self.path)
        return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}

    # ---------------- GET ----------------
    def do_GET(self):
        path, q = self.query()
        if path == "/":
            with open(UI_FILE, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)
            return
        if not self.authed():
            return self.send_json(401, {"error": "Login required."})
        try:
            if path == "/api/list":
                target = safe_path(q.get("path"))
                items = []
                for e in os.scandir(target):
                    st = e.stat()
                    items.append({"name": e.name, "dir": e.is_dir(),
                                  "size": 0 if e.is_dir() else st.st_size, "mtime": int(st.st_mtime)})
                items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
                rel = os.path.relpath(target, BASE_DIR)
                return self.send_json(200, {"path": "" if rel == "." else rel.replace(os.sep, "/"), "items": items})
            if path == "/api/download":
                target = safe_path(q.get("path"))
                if not os.path.isfile(target):
                    return self.send_json(404, {"error": "File not found."})
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(target)))
                self.send_header("Content-Disposition",
                                 "attachment; filename*=UTF-8''" + quote(os.path.basename(target)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                with open(target, "rb") as f:
                    while chunk := f.read(CHUNK):
                        self.wfile.write(chunk)
                return
            return self.send_json(404, {"error": "Not found."})
        except PermissionError as e:
            self.send_json(403, {"error": str(e) or "Access denied."})
        except OSError as e:
            if isinstance(e, ConnectionError):
                raise
            self.send_json(400, {"error": e.strerror or "Error."})

    # ---------------- POST ----------------
    def do_POST(self):
        path, q = self.query()
        if path == "/api/upload":
            self.close_connection = True  # body is streamed; don't reuse the socket
        if path == "/api/login":
            try:
                n = min(int(self.headers.get("Content-Length", 0)), 4096)
                pw = str(json.loads(self.rfile.read(n) or b"{}").get("password", ""))
            except (ValueError, AttributeError):
                return self.send_json(400, {"error": "Bad request."})
            if compare_digest(pw.encode(), PASSWORD.encode()):
                token = secrets.token_urlsafe(32)
                SESSIONS.add(token)
                return self.send_json(200, {"ok": True}, {
                    "Set-Cookie": f"virtu_session={token}; HttpOnly; SameSite=Strict; Path=/"})
            time.sleep(1)  # slow down password guessing
            return self.send_json(401, {"error": "Wrong password."})
        if not self.authed():
            return self.send_json(401, {"error": "Login required."})
        try:
            if path == "/api/upload":
                length = int(self.headers.get("Content-Length", -1))
                if length < 0 or length > MAX_UPLOAD:
                    return self.send_json(413, {"error": "File too large."})
                folder = safe_path(q.get("path"))
                dest = safe_path(os.path.relpath(os.path.join(folder, clean_name(q.get("name"))), BASE_DIR))
                if os.path.isdir(dest):
                    return self.send_json(400, {"error": "A folder with that name exists."})
                tmp = dest + ".part"
                try:
                    with open(tmp, "wb") as f:
                        left = length
                        while left:
                            chunk = self.rfile.read(min(CHUNK, left))
                            if not chunk:
                                raise ConnectionError("Upload interrupted")
                            f.write(chunk)
                            left -= len(chunk)
                    os.replace(tmp, dest)
                except BaseException:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    raise
                return self.send_json(200, {"ok": True})
            if path == "/api/mkdir":
                os.mkdir(safe_path(os.path.join(q.get("path", ""), clean_name(q.get("name")))))
                return self.send_json(200, {"ok": True})
            if path == "/api/delete":
                target = safe_path(q.get("path"))
                if target == BASE_DIR:
                    raise PermissionError("Access denied.")
                if os.path.isfile(target):
                    os.remove(target)
                elif os.path.isdir(target):
                    os.rmdir(target)
                else:
                    return self.send_json(404, {"error": "Item not found."})
                return self.send_json(200, {"ok": True})
            self.send_json(404, {"error": "Not found."})
        except PermissionError as e:
            self.send_json(403, {"error": str(e) or "Access denied."})
        except ValueError as e:
            self.send_json(400, {"error": str(e)})
        except OSError as e:
            if isinstance(e, ConnectionError):
                raise
            self.send_json(400, {"error": "Folder is not empty." if e.errno in (39, 66, 145) else (e.strerror or "Error.")})


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"[+] Storage folder : {BASE_DIR}")
    print(f"[+] Password       : {PASSWORD}")
    print(f"[+] Share this link: http://{lan_ip()}:{PORT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[!] Server stopped.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
