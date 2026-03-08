# CLAUDE.md — AI Assistant Guide for DEDSEC_WI-FIDAR

## Project Overview

**DEDSEC_WI-FIDAR** is a Linux-based Wi-Fi mapping and distance estimation tool designed for network analysis. It scans available Wi-Fi networks in the surrounding area and uses signal strength data (RSSI) to estimate the physical distance to each detected network.

- **Author**: 0xbit ([@0xbitx](https://github.com/0xbitx))
- **License**: MIT (2024)
- **Upstream repo**: https://github.com/0xbitx/DEDSEC_WI-FIDAR

---

## Repository Structure

```
DEDSEC_WI-FIDAR/
├── LICENSE              # MIT License
├── README.md            # Project documentation and installation guide
└── dedsec_wi-fidar      # Main executable (compiled binary, ~4.8MB ELF)
```

> **Note**: This repository ships only the compiled binary. There is no Python source code checked in. The binary is a self-contained executable compiled from Python using **Nuitka** (Python-to-C compiler), built with GCC 14.2.0-19 (Debian), embedding the Python runtime and all dependencies.

---

## Technical Stack

The tool is built on Python and relies on the following libraries (installed as dependencies):

| Library      | Purpose                                      |
|-------------|----------------------------------------------|
| `scapy`      | Wi-Fi packet capture and network scanning    |
| `tabulate`   | Tabular output formatting in the terminal    |
| `pandas`     | Data collection and manipulation             |
| `matplotlib` | Signal/distance data visualization           |
| `pyudev`     | Linux device enumeration (network interfaces)|
| `psutil`     | System and process utilities                 |

**Compilation**: Python source compiled to C/ELF via [Nuitka](https://nuitka.net/), then compiled with GCC 14.2.0-19 (Debian). The binary is statically linked x86-64 ELF.

**Platform**: Linux only (requires raw socket access for Wi-Fi scanning)

**Tested on**:
- Kali Linux
- Parrot OS
- Ubuntu

---

## Installation & Usage

### Installation

```bash
git clone https://github.com/0xbitx/DEDSEC_WI-FIDAR.git
cd DEDSEC_WI-FIDAR
sudo pip install scapy tabulate pandas matplotlib pyudev psutil
chmod +x dedsec_wi-fidar
```

### Running

```bash
sudo ./dedsec_wi-fidar
```

> **Requires root/sudo** — Wi-Fi scanning with Scapy requires raw socket access (CAP_NET_RAW), which is only available to root or processes with the appropriate capability.

---

## Key Conventions & Notes for AI Assistants

### Binary-Only Distribution
- The `dedsec_wi-fidar` file is a **compiled ELF binary**, not a shell script or raw Python file. Do not attempt to read or modify it as text.
- The binary is ~4.8MB, indicative of a bundled runtime (e.g., PyInstaller).
- Source code modifications are **not possible** via this repository alone — upstream source would be required.

### No Build System
- There is no `Makefile`, `setup.py`, `pyproject.toml`, `requirements.txt`, or CI/CD configuration in this repo.
- The dependency list lives only in `README.md`.

### No Tests
- There is no test suite, test directory, or testing framework in this repository.

### Permissions
- The binary must be executable: `chmod +x dedsec_wi-fidar`
- Always run with `sudo` for Wi-Fi interface access.

### Security Context
- This tool performs passive Wi-Fi scanning. It is intended for **educational and authorized network analysis** only.
- Use only on networks and environments you own or have explicit permission to analyze.
- The README includes a disclaimer: the author is not responsible for misuse.

---

## Git Workflow

- **Main branch**: `master` / `main`
- **Feature branches**: follow the `claude/<description>-<id>` naming convention for AI-assisted development
- **Remote**: `origin` pointing to the project repository

### Development Branch

All AI-assisted changes should be developed on: `claude/add-claude-documentation-CQytW`

```bash
git checkout claude/add-claude-documentation-CQytW
# make changes
git add <files>
git commit -m "descriptive message"
git push -u origin claude/add-claude-documentation-CQytW
```

---

## What AI Assistants Should and Should Not Do

### Can Do
- Update `README.md` with improved documentation, formatting, or clarity
- Add/update `CLAUDE.md`
- Analyze the tool's behavior based on README and observable output
- Help write wrapper scripts or helper utilities around the binary
- Advise on dependency management, environment setup, or platform compatibility

### Cannot Do
- Modify the compiled binary `dedsec_wi-fidar` directly
- Add unit tests (no source to test against)
- Refactor or extend the Python source (not available in this repo)
- Add a build pipeline without access to the original source

---

## Common Tasks

| Task | Command |
|------|---------|
| Install dependencies | `sudo pip install scapy tabulate pandas matplotlib pyudev psutil` |
| Make binary executable | `chmod +x dedsec_wi-fidar` |
| Run the tool | `sudo ./dedsec_wi-fidar` |
| Check git status | `git status` |
| Push to feature branch | `git push -u origin claude/add-claude-documentation-CQytW` |
