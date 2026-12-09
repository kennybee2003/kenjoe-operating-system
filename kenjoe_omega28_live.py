import os
import sys
import json
import time
import shutil
import asyncio
import hashlib
from pathlib import Path
from datetime import datetime, timezone

try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.responses import HTMLResponse
    import uvicorn
except ImportError:
    print("Missing dependencies. Run: pip install fastapi uvicorn websockets")
    sys.exit(1)

BASE_DIR = Path(__file__).resolve().parent / "KenJoe_OS_Omega28_Live"
ACTIVE_DIR = BASE_DIR / "active_code"
STAGING_DIR = BASE_DIR / "prepositioner_stage"
VAULT_DIR = BASE_DIR / "qflip_vault"
BACKUP_DIR = BASE_DIR / "verified_backups"
MANIFEST_FILE = VAULT_DIR / "qflip_manifest.json"
AUDIT_LOG = VAULT_DIR / "omega28_audit.log"

CHECK_INTERVAL_SECONDS = 300
APPROVAL_TOKEN = "APPROVE-OMEGA-2.8"

app = FastAPI(title="KenJoe OS — Omega 2.8 Live Validator")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class Omega28Engine:
    def __init__(self):
        for d in (ACTIVE_DIR, STAGING_DIR, VAULT_DIR, BACKUP_DIR):
            d.mkdir(parents=True, exist_ok=True)
        self.logs: list[str] = []
        self.seconds_remaining = CHECK_INTERVAL_SECONDS
        self.last_status = "SEALED"
        self.discrepancies: list[str] = []
        self._bootstrap_if_empty()

    def log(self, level: str, msg: str):
        line = f"[{utc_now()}] [{level}] {msg}"
        print(line)
        self.logs.insert(0, line)
        self.logs = self.logs[:100]
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _bootstrap_if_empty(self):
        kernel = ACTIVE_DIR / "kenjoe_kernel.py"
        if not kernel.exists():
            kernel.write_text(
                '"""KenJoe OS Omega 2.8 Protected Kernel."""\n'
                'def status(): return "VERIFIED_ACTIVE"\n',
                encoding="utf-8",
            )
        if not MANIFEST_FILE.exists():
            self.seal_baseline()
            self.create_backup("initial_baseline")

    def scan_dir(self, target: Path) -> dict:
        inv = {}
        for root, _, files in os.walk(target):
            for fname in sorted(files):
                full = Path(root) / fname
                rel = str(full.relative_to(target))
                inv[rel] = {
                    "sha256": sha256_file(full),
                    "size": full.stat().st_size,
                }
        return inv

    def get_anchor_hash(self) -> str:
        if not MANIFEST_FILE.exists():
            return "UNSEALED"
        return hashlib.sha256(MANIFEST_FILE.read_bytes()).hexdigest()

    def seal_baseline(self):
        inv = self.scan_dir(ACTIVE_DIR)
        manifest = {
            "version": "OMEGA-2.8",
            "sealed_at": utc_now(),
            "file_count": len(inv),
            "files": inv,
        }
        MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        self.last_status = "SEALED"
        self.discrepancies = []
        self.log("VAULT", f"QFLIP Master Vault sealed ({len(inv)} active files).")

    def create_backup(self, tag: str) -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        name = f"backup_{tag}_{stamp}"
        shutil.copytree(ACTIVE_DIR, BACKUP_DIR / name)
        self.log("BACKUP", f"Verified snapshot stored: {name}")
        return name

    def rollback_latest(self) -> tuple[bool, str]:
        backups = sorted([p for p in BACKUP_DIR.iterdir() if p.is_dir()])
        if not backups:
            self.log("ERROR", "No verified backups available for rollback.")
            return False, "No backups available."
        latest = backups[-1]
        shutil.rmtree(ACTIVE_DIR)
        shutil.copytree(latest, ACTIVE_DIR)
        self.seal_baseline()
        self.log("ROLLBACK", f"Active code restored from {latest.name} and re-sealed.")
        return True, f"Restored from {latest.name}"

    def verify_integrity(self) -> bool:
        if not MANIFEST_FILE.exists():
            self.seal_baseline()
            return True
        sealed = json.loads(MANIFEST_FILE.read_text(encoding="utf-8")).get("files", {})
        current = self.scan_dir(ACTIVE_DIR)
        issues = []

        for rel, meta in sealed.items():
            if rel not in current:
                issues.append(f"MISSING: {rel}")
            elif current[rel]["sha256"] != meta["sha256"]:
                issues.append(f"MODIFIED: {rel}")
        for rel in current:
            if rel not in sealed:
                issues.append(f"UNEXPECTED: {rel}")

        self.discrepancies = issues
        if issues:
            self.last_status = "ALERT"
            for i in issues:
                self.log("ALERT", f"Discrepancy detected -> {i}")
            return False

        self.last_status = "SEALED"
        self.log("VERIFY", "Integrity sweep passed — zero unauthorized changes.")
        return True

    def list_staged(self) -> list[str]:
        return [str(p.relative_to(STAGING_DIR)) for p in STAGING_DIR.rglob("*") if p.is_file()]

    def promote_staged(self, token: str) -> tuple[bool, str]:
        staged = self.list_staged()
        if not staged:
            return False, "Prepositioner staging queue is empty."
        if token.strip().upper() != APPROVAL_TOKEN:
            self.log("GATE_BLOCKED", "Invalid operator approval token.")
            return False, "Invalid approval token."
        if not self.verify_integrity():
            self.log("GATE_BLOCKED", "Cannot promote while active code has integrity alerts.")
            return False, "Active code integrity alert — rollback first."

        self.create_backup("pre_promote")
        for rel in staged:
            src = STAGING_DIR / rel
            dst = ACTIVE_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            src.unlink()
            self.log("PROMOTE", f"Promoted staged file -> {rel}")

        self.seal_baseline()
        return True, f"Promoted {len(staged)} file(s) and re-sealed QFLIP vault."

    def snapshot_state(self) -> dict:
        backups = sorted([p.name for p in BACKUP_DIR.iterdir() if p.is_dir()])
        return {
            "status": self.last_status,
            "seconds_remaining": self.seconds_remaining,
            "anchor_hash": self.get_anchor_hash(),
            "staged_files": self.list_staged(),
            "discrepancies": self.discrepancies,
            "backup_count": len(backups),
            "latest_backup": backups[-1] if backups else "NONE",
            "logs": self.logs[:25],
        }


engine = Omega28Engine()
connected_clients: set[WebSocket] = set()


async def broadcast_state():
    if not connected_clients:
        return
    payload = json.dumps(engine.snapshot_state())
    dead = []
    for ws in connected_clients:
        try:
            await ws.send_text(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        connected_clients.discard(ws)


@app.on_event("startup")
async def start_integrity_loop():
    async def ticker():
        while True:
            await asyncio.sleep(1)
            engine.seconds_remaining -= 1
            if engine.seconds_remaining <= 0:
                engine.seconds_remaining = CHECK_INTERVAL_SECONDS
                engine.verify_integrity()
            await broadcast_state()

    asyncio.create_task(ticker())


HUD_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>KENJOE OS // OMEGA 2.8 LIVE VALIDATOR</title>
<style>
  :root {
    --bg: #03060c; --panel: rgba(9, 18, 32, 0.78);
    --cyan: #00f3ff; --emerald: #00ff9d; --crimson: #ff2a5f;
    --border: rgba(0, 243, 255, 0.22); --text: #e2f1ff; --muted: #6c8aa8;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: radial-gradient(circle at 50% 0%, #0b1d38 0%, var(--bg) 72%);
    color: var(--text); font-family: 'Segoe UI', Consolas, monospace;
    min-height: 100vh; padding: 24px;
  }
  header {
    display: flex; justify-content: space-between; align-items: center;
    padding: 18px 24px; border: 1px solid var(--border); border-radius: 10px;
    background: var(--panel); box-shadow: 0 0 28px rgba(0, 243, 255, 0.14);
    margin-bottom: 22px;
  }
  h1 { font-size: 1.3rem; letter-spacing: 3px; color: var(--cyan); text-shadow: 0 0 12px rgba(0,243,255,0.7); }
  .sub { font-size: 0.78rem; color: var(--muted); letter-spacing: 1px; margin-top: 4px; }
  .badge {
    padding: 8px 16px; border-radius: 999px; font-size: 0.82rem; font-weight: 700;
    border: 1px solid var(--emerald); color: var(--emerald); background: rgba(0,255,157,0.08);
    box-shadow: 0 0 14px rgba(0,255,157,0.25);
  }
  .badge.alert {
    border-color: var(--crimson); color: var(--crimson); background: rgba(255,42,95,0.12);
    box-shadow: 0 0 18px rgba(255,42,95,0.45);
  }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
    padding: 20px; box-shadow: inset 0 0 20px rgba(0,243,255,0.04);
  }
  .card h2 {
    font-size: 0.82rem; letter-spacing: 2px; color: var(--cyan);
    border-bottom: 1px solid var(--border); padding-bottom: 8px; margin-bottom: 12px;
  }
  .big { font-size: 2.1rem; font-weight: 700; text-shadow: 0 0 12px rgba(0,243,255,0.55); margin: 6px 0; }
  .hash {
    margin-top: 10px; padding: 10px; background: rgba(0,0,0,0.45);
    border-left: 3px solid var(--cyan); font-size: 0.74rem; word-break: break-all; color: #9ad8ff;
  }
  .actions { display: flex; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
  button {
    cursor: pointer; padding: 9px 15px; border-radius: 6px; font-weight: 600;
    border: 1px solid var(--cyan); background: rgba(0,243,255,0.12); color: var(--cyan);
    transition: 0.2s;
  }
  button:hover { background: var(--cyan); color: #02060c; box-shadow: 0 0 16px var(--cyan); }
  button.ok { border-color: var(--emerald); color: var(--emerald); background: rgba(0,255,157,0.1); }
  button.ok:hover { background: var(--emerald); color: #02060c; box-shadow: 0 0 16px var(--emerald); }
  button.warn { border-color: var(--crimson); color: var(--crimson); background: rgba(255,42,95,0.1); }
  button.warn:hover { background: var(--crimson); color: #fff; box-shadow: 0 0 16px var(--crimson); }
  .logs {
    margin-top: 20px; background: rgba(2,5,11,0.88); border: 1px solid var(--border);
    border-radius: 10px; padding: 16px; max-height: 260px; overflow-y: auto;
    font-size: 0.79rem; line-height: 1.65;
  }
  .logs div { border-bottom: 1px solid rgba(255,255,255,0.04); padding: 2px 0; }
</style>
</head>
<body>
  <header>
    <div>
      <h1>KENJOE OS // OMEGA 2.8 LIVE</h1>
      <div class="sub">REAL-TIME MULTIVERSE VALIDATOR &amp; QFLIP MASTER VAULT</div>
    </div>
    <div id="statusBadge" class="badge">CONNECTING...</div>
  </header>

  <div class="grid">
    <div class="card">
      <h2>5-MINUTE INTEGRITY LOOP</h2>
      <div class="big" id="timer">05:00</div>
      <div class="sub">Automated SHA-256 verification sweep</div>
      <div class="actions">
        <button onclick="sendCmd('verify')">VERIFY NOW</button>
        <button class="warn" onclick="sendCmd('rollback')">ROLLBACK TO BACKUP</button>
      </div>
    </div>

    <div class="card">
      <h2>QFLIP MASTER VAULT</h2>
      <div class="big" id="vaultState">SEALED</div>
      <div class="sub" id="backupMeta">Latest Backup: --</div>
      <div class="hash" id="anchorHash">--</div>
    </div>

    <div class="card">
      <h2>PREPOSITIONER STAGING GATE</h2>
      <div class="big" id="stagedCount">0 STAGED</div>
      <div class="sub" id="stagedList">Drop files into prepositioner_stage/</div>
      <div class="actions">
        <button class="ok" onclick="approvePromote()">APPROVE &amp; PROMOTE</button>
      </div>
    </div>
  </div>

  <div class="logs" id="logFeed"></div>

<script>
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onmessage = (ev) => {
    const data = JSON.parse(ev.data);
    const m = String(Math.floor(data.seconds_remaining / 60)).padStart(2, '0');
    const s = String(data.seconds_remaining % 60).padStart(2, '0');
    document.getElementById('timer').textContent = `${m}:${s}`;
    document.getElementById('vaultState').textContent = data.status;
    document.getElementById('anchorHash').textContent = data.anchor_hash;
    document.getElementById('backupMeta').textContent = `Latest Backup: ${data.latest_backup} (${data.backup_count} total)`;

    const badge = document.getElementById('statusBadge');
    badge.textContent = data.status === 'SEALED' ? 'GUARD GATE SEALED' : `ALERT (${data.discrepancies.length} ISSUES)`;
    badge.className = data.status === 'SEALED' ? 'badge' : 'badge alert';

    document.getElementById('stagedCount').textContent = `${data.staged_files.length} STAGED`;
    document.getElementById('stagedList').textContent = data.staged_files.length
      ? data.staged_files.join(', ')
      : 'Drop files into prepositioner_stage/';

    const feed = document.getElementById('logFeed');
    feed.innerHTML = data.logs.map(l => `<div>${l}</div>`).join('');
  };

  function sendCmd(action, token = '') {
    ws.send(JSON.stringify({ action, token }));
  }

  function approvePromote() {
    const token = prompt('Enter Operator Approval Token (APPROVE-OMEGA-2.8):');
    if (token !== null) sendCmd('promote', token);
  }
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def serve_hud():
    return HUD_PAGE


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    connected_clients.add(ws)
    await ws.send_text(json.dumps(engine.snapshot_state()))
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            act = msg.get("action")
            if act == "verify":
                engine.seconds_remaining = CHECK_INTERVAL_SECONDS
                engine.verify_integrity()
            elif act == "rollback":
                engine.rollback_latest()
            elif act == "promote":
                engine.promote_staged(msg.get("token", ""))
            await broadcast_state()
    except WebSocketDisconnect:
        connected_clients.discard(ws)


if __name__ == "__main__":
    print(f"[BOOT] Workspace initialized at: {BASE_DIR}")
    print("[HUD]  Open http://127.0.0.1:8028 in your browser")
    uvicorn.run(app, host="127.0.0.1", port=8028, log_level="warning")