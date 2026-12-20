from collections import defaultdict, deque
import hmac
import json
import socket
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from config.settings import load_settings
from database.sqlite_manager import get_active_workspace_path, get_guest_db_path
from firebase.credential_store import credential_store


def _get_local_lan_ip():
    """Detect local LAN IPv4 address for mobile devices on the same Wi-Fi."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return "127.0.0.1"


def _default_mobile_snapshot(db_path=None):
    """Read-only thread-safe SQLite snapshot for the active workspace database."""
    target = db_path or get_active_workspace_path() or get_guest_db_path()
    if not target or not target.exists():
        return {"inventory": [], "alerts": [], "sales": {"count": 0, "revenue": 0.0}}
    conn = sqlite3.connect(str(target), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        meds = conn.execute(
            """
            SELECT m.medicine_id, m.medicine_name, m.category, m.barcode, m.minimum_stock,
                   COALESCE(SUM(CASE WHEN b.quantity > 0 AND date(b.expiry_date) >= date('now', 'localtime')
                                     THEN b.quantity ELSE 0 END), 0) AS available_stock
            FROM medicines m
            LEFT JOIN batches b ON m.medicine_id = b.medicine_id AND b.deleted_at IS NULL
            WHERE m.is_active = 1
            GROUP BY m.medicine_id
            ORDER BY m.medicine_name
            """
        ).fetchall()
        alerts = conn.execute(
            "SELECT alert_id, alert_type, message, created_at FROM inventory_alerts WHERE is_active = 1 ORDER BY alert_id DESC"
        ).fetchall()
        sales_row = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(total_amount_paise), 0) AS revenue_paise FROM sales WHERE deleted_at IS NULL"
        ).fetchone()
        return {
            "inventory": [dict(r) for r in meds],
            "alerts": [dict(r) for r in alerts],
            "sales": {
                "count": int(sales_row["count"]),
                "revenue": round(int(sales_row["revenue_paise"]) / 100.0, 2),
            },
        }
    finally:
        conn.close()


_MOBILE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>MediStock Mobile Companion</title>
<style>
  :root { --bg:#090E1A; --card:#131C2E; --border:#253349; --text:#EDF2FA; --muted:#9BA9BE; --accent:#39FF14; --mint:#36C6A7; }
  * { box-sizing:border-box; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
  body { margin:0; background:var(--bg); color:var(--text); padding:16px; max-width:680px; margin-inline:auto; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:16px; margin-bottom:14px; }
  .pill { display:inline-block; padding:4px 10px; border-radius:999px; font-size:12px; font-weight:700;
          background:rgba(57,255,20,.14); color:var(--accent); border:1px solid rgba(57,255,20,.45); }
  h1 { margin:6px 0 4px; font-size:22px; }
  .muted { color:var(--muted); font-size:13px; }
  input { width:100%; padding:11px 13px; border-radius:10px; border:1px solid var(--border);
          background:#162136; color:var(--text); font-size:14px; outline:none; }
  input:focus { border-color:var(--mint); }
  button { padding:10px 14px; border-radius:10px; border:none; font-weight:700; cursor:pointer;
           background:var(--mint); color:#08251F; font-size:13px; }
  .row { display:flex; gap:8px; margin-top:10px; }
  .kpis { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-top:10px; }
  .kpi { background:#162136; border:1px solid var(--border); border-radius:12px; padding:10px; }
  .kpi b { display:block; font-size:18px; color:var(--mint); margin-top:4px; }
  .item { display:flex; justify-content:space-between; align-items:center; padding:10px 0; border-bottom:1px solid var(--border); }
  .item:last-child { border-bottom:none; }
  .err { color:#FFB7B7; background:#3D252D; padding:10px; border-radius:10px; font-size:13px; display:none; margin-top:10px; }
</style>
</head>
<body>
  <div class="card">
    <span class="pill">● MEDISTOCK MOBILE BRIDGE</span>
    <h1>Mobile Companion</h1>
    <div class="muted">Live stock lookup, barcode scanner endpoint, and sales snapshot.</div>
    <div id="authBox" style="margin-top:12px;display:none;">
      <div class="muted">Enter your Pairing Token from MediStock Settings → Mobile App Bridge:</div>
      <div class="row">
        <input id="tokInput" placeholder="Pairing token" />
        <button onclick="unlock()">Connect</button>
      </div>
    </div>
    <div id="errBox" class="err"></div>
    <div class="kpis" id="kpis" style="display:none;">
      <div class="kpi"><span class="muted">Medicines</span><b id="kMed">0</b></div>
      <div class="kpi"><span class="muted">Sales</span><b id="kSales">0</b></div>
      <div class="kpi"><span class="muted">Revenue</span><b id="kRev">0</b></div>
    </div>
  </div>
  <div class="card" id="searchCard" style="display:none;">
    <input id="searchBox" placeholder="Search medicine name or barcode..." oninput="renderList()" />
    <div class="row">
      <input id="barcodeBox" placeholder="Exact barcode lookup..." />
      <button onclick="lookupBarcode()">Lookup Barcode</button>
    </div>
    <div id="barcodeRes" class="muted" style="margin-top:8px;"></div>
  </div>
  <div class="card" id="listCard" style="display:none;">
    <div style="font-weight:700;margin-bottom:6px;">Inventory Snapshot</div>
    <div id="invList"></div>
  </div>
<script>
let TOKEN = sessionStorage.getItem("medistock_mobile_token") || "";
let ITEMS = [];
async function api(path){
  const r = await fetch(path, { headers: { "X-MediStock-Token": TOKEN } });
  const data = await r.json();
  if(!r.ok) throw new Error(data.error || "Request failed");
  return data;
}
function unlock(){
  TOKEN = document.getElementById("tokInput").value.trim();
  if(TOKEN) sessionStorage.setItem("medistock_mobile_token", TOKEN);
  loadAll();
}
async function loadAll(){
  const err = document.getElementById("errBox");
  err.style.display = "none";
  if(!TOKEN){
    document.getElementById("authBox").style.display = "block";
    return;
  }
  try{
    const [inv, sales] = await Promise.all([api("/api/inventory"), api("/api/sales/summary")]);
    ITEMS = inv.items || [];
    document.getElementById("authBox").style.display = "none";
    document.getElementById("kpis").style.display = "grid";
    document.getElementById("searchCard").style.display = "block";
    document.getElementById("listCard").style.display = "block";
    document.getElementById("kMed").textContent = ITEMS.length;
    document.getElementById("kSales").textContent = sales.count;
    document.getElementById("kRev").textContent = Number(sales.revenue || 0).toFixed(2);
    renderList();
  }catch(e){
    document.getElementById("authBox").style.display = "block";
    err.textContent = e.message;
    err.style.display = "block";
  }
}
function renderList(){
  const q = (document.getElementById("searchBox").value || "").toLowerCase();
  const filtered = ITEMS.filter(x => (x.medicine_name||"").toLowerCase().includes(q) || (x.barcode||"").toLowerCase().includes(q));
  document.getElementById("invList").innerHTML = filtered.length ? filtered.map(x =>
    `<div class="item"><div><b>${x.medicine_name}</b><div class="muted">${x.category || "Medicine"} ${x.barcode ? "· ⌁ "+x.barcode : ""}</div></div><div><b>${x.available_stock}</b> <span class="muted">units</span></div></div>`
  ).join("") : '<div class="muted">No medicines match this filter.</div>';
}
async function lookupBarcode(){
  const code = document.getElementById("barcodeBox").value.trim();
  if(!code) return;
  const out = document.getElementById("barcodeRes");
  try{
    const d = await api("/api/barcode/" + encodeURIComponent(code));
    out.textContent = "Matched: " + d.medicine.medicine_name + " (" + d.medicine.available_stock + " in stock)";
  }catch(e){
    out.textContent = e.message;
  }
}
loadAll();
</script>
</body>
</html>
"""


class MobileBridgeService:
    """Embedded header-token REST bridge & Mobile Companion UI for MediStock."""

    DEFAULT_HOST = "127.0.0.1"
    RATE_LIMIT_MAX_REQUESTS = 120
    RATE_LIMIT_WINDOW_SECONDS = 60

    def __init__(self, snapshot_provider=None):
        self._snapshot_provider = snapshot_provider or _default_mobile_snapshot
        self._server = None
        self._thread = None
        self._lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._request_log = defaultdict(deque)
        self._auth_token = None
        self.port = None
        self.token = None
        self.host = self.DEFAULT_HOST
        self.allow_remote = False

    def is_running(self):
        return self._server is not None

    def rotate_token(self):
        """Generate a new cryptographic token and apply it immediately."""
        new_token = credential_store.rotate_mobile_token()
        with self._lock:
            self._auth_token = new_token
            self.token = new_token
        return new_token

    def start(self, host=None, port=None, token=None, allow_remote=False, rate_limit=None):
        with self._lock:
            if self._server is not None:
                return self.port
            settings = load_settings()
            bind_host = (host or ("0.0.0.0" if allow_remote else self.DEFAULT_HOST)).strip()
            if bind_host not in ("127.0.0.1", "localhost", "::1") and not allow_remote:
                raise PermissionError(
                    "Remote network access is disabled by default. Explicit confirmation is required to bind externally."
                )
            bind_port = int(port if port is not None else settings.get("mobile_api_port", 8765))
            if token is not None:
                auth_token = str(token).strip()
                if not auth_token:
                    raise ValueError("Mobile API token must not be empty.")
            else:
                auth_token = credential_store.get_or_create_mobile_token()

            self._auth_token = auth_token
            self.token = auth_token
            self.allow_remote = bool(allow_remote)
            max_requests = int(rate_limit or self.RATE_LIMIT_MAX_REQUESTS)
            window_seconds = self.RATE_LIMIT_WINDOW_SECONDS
            provider = self._snapshot_provider
            service_ref = self

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    # Do not log request paths, tokens, or secrets
                    return

                def _check_rate_limit(self):
                    client_ip = (self.client_address[0] if self.client_address else "unknown") or "unknown"
                    now = time.monotonic()
                    with service_ref._rate_lock:
                        bucket = service_ref._request_log[client_ip]
                        while bucket and now - bucket[0] > window_seconds:
                            bucket.popleft()
                        if len(bucket) >= max_requests:
                            return False
                        bucket.append(now)
                    return True

                def _authorized(self):
                    parsed = urlparse(self.path)
                    # Reject tokens sent via URL query strings
                    if "token=" in (parsed.query or ""):
                        return False
                    header_token = (self.headers.get("X-MediStock-Token") or "").strip()
                    expected = service_ref._auth_token or ""
                    if not header_token or not expected:
                        return False
                    return hmac.compare_digest(header_token, expected)

                def _send_json(self, status, payload):
                    body = json.dumps(payload).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def _send_html(self, html_text):
                    body = html_text.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_GET(self):
                    if not self._check_rate_limit():
                        return self._send_json(429, {"error": "Rate limit exceeded. Try again shortly."})

                    parsed = urlparse(self.path)
                    path = parsed.path.rstrip("/") or "/"

                    if path == "/":
                        return self._send_html(_MOBILE_HTML)

                    if not self._authorized():
                        return self._send_json(
                            401,
                            {"error": "Missing or invalid X-MediStock-Token header. Query tokens are disabled."},
                        )

                    snap = provider()
                    if path == "/api/health":
                        return self._send_json(200, {
                            "status": "ok",
                            "app": "MediStock Mobile Bridge",
                            "inventory_count": len(snap["inventory"]),
                        })
                    if path == "/api/inventory":
                        return self._send_json(200, {"items": snap["inventory"]})
                    if path == "/api/alerts":
                        return self._send_json(200, {"alerts": snap["alerts"]})
                    if path == "/api/sales/summary":
                        return self._send_json(200, snap["sales"])
                    if path.startswith("/api/barcode/"):
                        raw_code = path.split("/api/barcode/", 1)[1]
                        code = unquote(raw_code).strip()
                        if not code or len(code) > 64 or not all(32 < ord(ch) < 127 for ch in code):
                            return self._send_json(400, {"error": "Invalid barcode format"})
                        match = next(
                            (m for m in snap["inventory"] if str(m.get("barcode") or "") == code),
                            None,
                        )
                        if match is None:
                            return self._send_json(404, {"error": "Barcode not found"})
                        return self._send_json(200, {"medicine": match})
                    return self._send_json(404, {"error": "Endpoint not found"})

            self._server = ThreadingHTTPServer((bind_host, bind_port), Handler)
            self.host = bind_host
            self.port = self._server.server_address[1]
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="medistock-mobile-bridge",
                daemon=True,
            )
            self._thread.start()
            return self.port

    def stop(self):
        with self._lock:
            if self._server is not None:
                self._server.shutdown()
                self._server.server_close()
                self._server = None
                self._thread = None
                self.port = None
                self.allow_remote = False
                self.host = self.DEFAULT_HOST

    def pairing_info(self):
        settings = load_settings()
        port = self.port or int(settings.get("mobile_api_port", 8765))
        token = self._auth_token or self.token or credential_store.get_or_create_mobile_token()
        lan_ip = _get_local_lan_ip()
        local_base = f"http://127.0.0.1:{port}"
        lan_base = f"http://{lan_ip}:{port}"
        return {
            "running": self.is_running(),
            "host": self.host,
            "allow_remote": self.allow_remote,
            "base_url": local_base,
            "lan_base_url": lan_base,
            "local_url": f"{local_base}/",
            "lan_url": f"{lan_base}/" if self.allow_remote else f"{local_base}/",
            "token": token,
            "endpoints": [
                "/api/health",
                "/api/inventory",
                "/api/barcode/<code>",
                "/api/alerts",
                "/api/sales/summary",
            ],
        }


mobile_bridge_service = MobileBridgeService()
