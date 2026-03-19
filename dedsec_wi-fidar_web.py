#!/usr/bin/env python3
"""
DEDSEC_WI-FIDAR Web Interface
Remote Wi-Fi scanning and distance estimation via browser.
Designed for Raspberry Pi — access from any device on your network.
"""

import subprocess
import re
import math
import json
import time
import threading
import os
from datetime import datetime
from flask import Flask, render_template_string, jsonify, request

app = Flask(__name__)

# ── scan state ────────────────────────────────────────────────────────────────
_scan_lock  = threading.Lock()
_scan_cache = {"networks": [], "timestamp": None, "scanning": False, "error": None}


# ── Wi-Fi scanning ────────────────────────────────────────────────────────────

def get_interfaces():
    """Return list of wireless interfaces."""
    try:
        out = subprocess.check_output(["iw", "dev"], text=True, timeout=5)
        return re.findall(r"Interface\s+(\S+)", out)
    except Exception:
        pass
    try:
        out = subprocess.check_output(["iwconfig"], text=True, stderr=subprocess.DEVNULL, timeout=5)
        return re.findall(r"^(\S+)\s+IEEE", out, re.MULTILINE)
    except Exception:
        return []


def rssi_to_distance(rssi_dbm: float, freq_mhz: float = 2437.0) -> float:
    """
    Free-Space Path Loss model.
    distance (m) = 10 ^ ((FSPL - 20*log10(f) + 147.55) / 20)
    FSPL = Tx_power - RSSI   (assume Tx = 20 dBm typical AP)
    """
    TX_POWER_DBM = 20
    path_loss = TX_POWER_DBM - rssi_dbm
    freq_hz   = freq_mhz * 1e6
    exp = (path_loss - 20 * math.log10(freq_hz) + 147.55) / 20.0
    return round(10 ** exp, 2)


def rssi_quality(rssi: float) -> str:
    if rssi >= -50:  return "Excellent"
    if rssi >= -60:  return "Good"
    if rssi >= -70:  return "Fair"
    if rssi >= -80:  return "Weak"
    return "Very Weak"


def parse_iwlist(output: str) -> list[dict]:
    networks = []
    cells = re.split(r"Cell \d+ - ", output)
    for cell in cells[1:]:
        net = {}
        # BSSID
        m = re.search(r"Address:\s*([0-9A-Fa-f:]{17})", cell)
        net["bssid"] = m.group(1).upper() if m else "Unknown"
        # SSID
        m = re.search(r'ESSID:"([^"]*)"', cell)
        net["ssid"] = m.group(1) if m else "<Hidden>"
        # Signal
        m = re.search(r"Signal level=(-\d+)\s*dBm", cell)
        if not m:
            m = re.search(r"Signal level=(\d+)/100", cell)
            rssi = int(m.group(1)) - 100 if m else -100
        else:
            rssi = int(m.group(1))
        net["rssi"] = rssi
        # Frequency
        m = re.search(r"Frequency:([\d.]+)\s*GHz", cell)
        freq_mhz = float(m.group(1)) * 1000 if m else 2437.0
        net["freq_mhz"]  = freq_mhz
        net["band"]      = "5 GHz" if freq_mhz > 3000 else "2.4 GHz"
        # Channel
        m = re.search(r"Channel[:\s]+(\d+)", cell)
        net["channel"] = int(m.group(1)) if m else "?"
        # Encryption
        enc = "Open"
        if re.search(r"Encryption key:on", cell):
            enc = "WPA2" if re.search(r"WPA2", cell, re.IGNORECASE) else "WEP/WPA"
        net["encryption"] = enc
        # Distance estimate
        net["distance_m"] = rssi_to_distance(rssi, freq_mhz)
        net["quality"]    = rssi_quality(rssi)
        networks.append(net)
    return networks


def parse_iw_scan(output: str) -> list[dict]:
    networks = []
    blocks = re.split(r"BSS ([0-9a-f:]{17})", output)
    i = 1
    while i < len(blocks) - 1:
        bssid  = blocks[i].upper()
        body   = blocks[i + 1]
        i += 2
        net    = {"bssid": bssid}
        m = re.search(r'SSID:\s*(.*)', body)
        net["ssid"] = m.group(1).strip() if m and m.group(1).strip() else "<Hidden>"
        m = re.search(r'signal:\s*(-[\d.]+)\s*dBm', body)
        rssi = float(m.group(1)) if m else -100.0
        net["rssi"] = rssi
        m = re.search(r'freq:\s*(\d+)', body)
        freq_mhz = float(m.group(1)) if m else 2437.0
        net["freq_mhz"]  = freq_mhz
        net["band"]      = "5 GHz" if freq_mhz > 3000 else "2.4 GHz"
        m = re.search(r'DS Parameter set: channel (\d+)', body)
        net["channel"]   = int(m.group(1)) if m else "?"
        enc = "Open"
        if re.search(r"RSN:", body):        enc = "WPA2/WPA3"
        elif re.search(r"WPA:", body):      enc = "WPA"
        elif re.search(r"Privacy", body):   enc = "WEP"
        net["encryption"] = enc
        net["distance_m"] = rssi_to_distance(rssi, freq_mhz)
        net["quality"]    = rssi_quality(rssi)
        networks.append(net)
    return sorted(networks, key=lambda x: x["rssi"], reverse=True)


def do_scan(interface: str) -> tuple[list, str | None]:
    """Attempt scan via iw, fall back to iwlist."""
    # Try iw first (modern)
    try:
        out = subprocess.check_output(
            ["iw", "dev", interface, "scan"],
            text=True, stderr=subprocess.STDOUT, timeout=20
        )
        nets = parse_iw_scan(out)
        if nets:
            return nets, None
    except subprocess.TimeoutExpired:
        return [], "Scan timed out."
    except subprocess.CalledProcessError as e:
        pass  # fall through to iwlist
    except FileNotFoundError:
        pass

    # Fall back to iwlist
    try:
        out = subprocess.check_output(
            ["iwlist", interface, "scan"],
            text=True, stderr=subprocess.STDOUT, timeout=20
        )
        return parse_iwlist(out), None
    except subprocess.TimeoutExpired:
        return [], "Scan timed out."
    except Exception as e:
        return [], str(e)


def background_scan(interface: str):
    global _scan_cache
    with _scan_lock:
        _scan_cache["scanning"] = True
        _scan_cache["error"]    = None
    nets, err = do_scan(interface)
    with _scan_lock:
        _scan_cache["networks"]  = nets
        _scan_cache["timestamp"] = datetime.now().strftime("%H:%M:%S")
        _scan_cache["scanning"]  = False
        _scan_cache["error"]     = err


# ── HTML template ─────────────────────────────────────────────────────────────

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0"/>
<meta name="theme-color" content="#0a0a0a"/>
<title>DEDSEC WI-FIDAR</title>
<style>
  :root {
    --bg:      #0a0a0a;
    --surface: #111;
    --card:    #161616;
    --border:  #222;
    --accent:  #00ff88;
    --accent2: #00ccff;
    --warn:    #ff6b35;
    --text:    #e0e0e0;
    --muted:   #666;
    --font:    'Courier New', monospace;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--font);
    min-height: 100vh;
  }
  header {
    background: var(--surface);
    border-bottom: 1px solid var(--accent);
    padding: 12px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: sticky;
    top: 0;
    z-index: 100;
    box-shadow: 0 2px 20px rgba(0,255,136,0.15);
  }
  .logo {
    font-size: 1.1rem;
    font-weight: bold;
    color: var(--accent);
    letter-spacing: 2px;
    text-shadow: 0 0 10px var(--accent);
  }
  .logo span { color: var(--accent2); }
  .status-bar {
    font-size: 0.7rem;
    color: var(--muted);
    text-align: right;
  }
  .status-bar .ts { color: var(--accent); }
  main { padding: 12px; max-width: 900px; margin: 0 auto; }
  .controls {
    display: flex;
    gap: 8px;
    margin-bottom: 14px;
    flex-wrap: wrap;
    align-items: center;
  }
  select {
    background: var(--card);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 10px 12px;
    font-family: var(--font);
    font-size: 0.85rem;
    flex: 1;
    min-width: 120px;
  }
  button {
    background: var(--accent);
    color: #000;
    border: none;
    border-radius: 6px;
    padding: 10px 20px;
    font-family: var(--font);
    font-size: 0.85rem;
    font-weight: bold;
    cursor: pointer;
    transition: all .2s;
    letter-spacing: 1px;
  }
  button:active { transform: scale(0.97); }
  button:disabled { background: var(--muted); cursor: not-allowed; }
  button.auto-btn {
    background: transparent;
    color: var(--accent2);
    border: 1px solid var(--accent2);
  }
  button.auto-btn.active {
    background: var(--accent2);
    color: #000;
  }
  .stats {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
    margin-bottom: 14px;
  }
  .stat-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px;
    text-align: center;
  }
  .stat-card .val {
    font-size: 1.4rem;
    font-weight: bold;
    color: var(--accent);
  }
  .stat-card .lbl { font-size: 0.65rem; color: var(--muted); margin-top: 2px; }
  .network-grid { display: flex; flex-direction: column; gap: 8px; }
  .net-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
    transition: border-color .2s;
  }
  .net-card:hover { border-color: var(--accent); }
  .net-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 8px;
  }
  .ssid {
    font-size: 1rem;
    font-weight: bold;
    color: var(--accent);
    word-break: break-all;
  }
  .distance {
    font-size: 0.9rem;
    font-weight: bold;
    color: var(--accent2);
    white-space: nowrap;
    margin-left: 8px;
  }
  .bssid { font-size: 0.7rem; color: var(--muted); margin-bottom: 6px; }
  .net-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    font-size: 0.72rem;
  }
  .tag {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 2px 7px;
    color: var(--text);
  }
  .tag.band-5  { border-color: var(--accent2); color: var(--accent2); }
  .tag.band-24 { border-color: #888; }
  .tag.enc-open { border-color: var(--warn); color: var(--warn); }
  .signal-bar {
    height: 4px;
    background: var(--border);
    border-radius: 2px;
    margin: 8px 0 4px;
    overflow: hidden;
  }
  .signal-fill { height: 100%; border-radius: 2px; transition: width .5s; }
  .quality-label { font-size: 0.65rem; color: var(--muted); text-align: right; }
  .pulse { animation: pulse 1s infinite; }
  @keyframes pulse {
    0%,100% { opacity: 1; }
    50%      { opacity: .4; }
  }
  .empty-state {
    text-align: center;
    padding: 40px 20px;
    color: var(--muted);
  }
  .empty-state .icon { font-size: 3rem; margin-bottom: 10px; }
  .error-msg {
    background: rgba(255,107,53,.1);
    border: 1px solid var(--warn);
    border-radius: 8px;
    padding: 10px 14px;
    color: var(--warn);
    font-size: 0.8rem;
    margin-bottom: 12px;
  }
  @media (min-width: 600px) {
    .network-grid { display: grid; grid-template-columns: 1fr 1fr; }
  }
</style>
</head>
<body>
<header>
  <div class="logo">DEDSEC <span>WI-FIDAR</span></div>
  <div class="status-bar">
    <div id="scan-status">Ready</div>
    <div>Last: <span class="ts" id="last-ts">—</span></div>
  </div>
</header>
<main>
  <div class="controls">
    <select id="iface-select">
      {% for iface in interfaces %}
      <option value="{{ iface }}">{{ iface }}</option>
      {% endfor %}
      {% if not interfaces %}
      <option value="">No interfaces found</option>
      {% endif %}
    </select>
    <button id="scan-btn" onclick="triggerScan()">&#9654; SCAN</button>
    <button class="auto-btn" id="auto-btn" onclick="toggleAuto()">AUTO</button>
  </div>

  <div id="error-box" class="error-msg" style="display:none"></div>

  <div class="stats">
    <div class="stat-card"><div class="val" id="stat-total">0</div><div class="lbl">NETWORKS</div></div>
    <div class="stat-card"><div class="val" id="stat-closest">—</div><div class="lbl">CLOSEST (m)</div></div>
    <div class="stat-card"><div class="val" id="stat-open">0</div><div class="lbl">OPEN</div></div>
  </div>

  <div class="network-grid" id="net-grid">
    <div class="empty-state">
      <div class="icon">&#128268;</div>
      <div>Press SCAN to detect networks</div>
    </div>
  </div>
</main>

<script>
let autoMode = false;
let autoTimer = null;
let scanning  = false;

function signalPercent(rssi) {
  return Math.max(0, Math.min(100, ((rssi + 100) / 60) * 100));
}
function signalColor(rssi) {
  if (rssi >= -50) return '#00ff88';
  if (rssi >= -60) return '#88ff00';
  if (rssi >= -70) return '#ffcc00';
  if (rssi >= -80) return '#ff8800';
  return '#ff4444';
}

function renderNetworks(data) {
  const grid   = document.getElementById('net-grid');
  const nets   = data.networks || [];
  const errBox = document.getElementById('error-box');

  if (data.error) {
    errBox.style.display = 'block';
    errBox.textContent   = '⚠ ' + data.error;
  } else {
    errBox.style.display = 'none';
  }

  if (nets.length === 0 && !data.scanning) {
    grid.innerHTML = '<div class="empty-state"><div class="icon">&#128565;</div><div>No networks found. Try running as root.</div></div>';
    return;
  }

  // Stats
  document.getElementById('stat-total').textContent = nets.length;
  const closest = nets.reduce((a, b) => (a.distance_m < b.distance_m ? a : b), nets[0]);
  document.getElementById('stat-closest').textContent = closest ? closest.distance_m : '—';
  document.getElementById('stat-open').textContent    = nets.filter(n => n.encryption === 'Open').length;

  grid.innerHTML = nets.map(n => {
    const pct   = signalPercent(n.rssi);
    const color = signalColor(n.rssi);
    const bandCls = n.band === '5 GHz' ? 'band-5' : 'band-24';
    const encCls  = n.encryption === 'Open' ? 'enc-open' : '';
    return `
    <div class="net-card">
      <div class="net-header">
        <div class="ssid">${escHtml(n.ssid)}</div>
        <div class="distance">${n.distance_m}m</div>
      </div>
      <div class="bssid">${n.bssid}</div>
      <div class="signal-bar"><div class="signal-fill" style="width:${pct}%;background:${color}"></div></div>
      <div class="quality-label">${n.rssi} dBm &mdash; ${n.quality}</div>
      <div class="net-meta" style="margin-top:6px">
        <span class="tag ${bandCls}">${n.band}</span>
        <span class="tag">CH ${n.channel}</span>
        <span class="tag ${encCls}">${n.encryption}</span>
      </div>
    </div>`;
  }).join('');
}

function escHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function setScanStatus(msg, pulse=false) {
  const el = document.getElementById('scan-status');
  el.textContent = msg;
  el.className   = pulse ? 'pulse' : '';
}

async function triggerScan() {
  if (scanning) return;
  const iface = document.getElementById('iface-select').value;
  if (!iface) return;
  scanning = true;
  document.getElementById('scan-btn').disabled = true;
  setScanStatus('Scanning…', true);

  try {
    await fetch('/scan?iface=' + encodeURIComponent(iface));
    await pollResult();
  } catch(e) {
    setScanStatus('Error: ' + e.message);
    scanning = false;
    document.getElementById('scan-btn').disabled = false;
  }
}

async function pollResult() {
  for (let i = 0; i < 40; i++) {
    await new Promise(r => setTimeout(r, 500));
    try {
      const resp = await fetch('/results');
      const data = await resp.json();
      if (data.timestamp) {
        document.getElementById('last-ts').textContent = data.timestamp;
      }
      if (!data.scanning) {
        renderNetworks(data);
        setScanStatus('Done');
        scanning = false;
        document.getElementById('scan-btn').disabled = false;
        return;
      }
    } catch(e) {}
  }
  setScanStatus('Timeout');
  scanning = false;
  document.getElementById('scan-btn').disabled = false;
}

function toggleAuto() {
  autoMode = !autoMode;
  const btn = document.getElementById('auto-btn');
  btn.classList.toggle('active', autoMode);
  if (autoMode) {
    triggerScan();
    autoTimer = setInterval(() => { if (!scanning) triggerScan(); }, 15000);
  } else {
    clearInterval(autoTimer);
  }
}

// Load last results on page load
fetch('/results').then(r=>r.json()).then(d => { if (d.networks.length) renderNetworks(d); });
</script>
</body>
</html>
"""

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    interfaces = get_interfaces()
    return render_template_string(HTML, interfaces=interfaces)


@app.route("/scan")
def scan():
    iface = request.args.get("iface", "")
    if not iface:
        return jsonify({"error": "No interface specified"}), 400
    t = threading.Thread(target=background_scan, args=(iface,), daemon=True)
    t.start()
    return jsonify({"status": "started"})


@app.route("/results")
def results():
    with _scan_lock:
        return jsonify(dict(_scan_cache))


@app.route("/interfaces")
def interfaces():
    return jsonify(get_interfaces())


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="DEDSEC WI-FIDAR Web Interface")
    parser.add_argument("--host",   default="0.0.0.0", help="Host to bind (default: 0.0.0.0)")
    parser.add_argument("--port",   default=8080,  type=int, help="Port (default: 8080)")
    parser.add_argument("--debug",  action="store_true")
    args = parser.parse_args()

    print(f"""
╔══════════════════════════════════════════╗
║         DEDSEC WI-FIDAR  WEB             ║
║  Open on your phone/tablet:              ║
║  http://<pi-ip>:{args.port:<5}                  ║
╚══════════════════════════════════════════╝
    """)

    app.run(host=args.host, port=args.port, debug=args.debug)
