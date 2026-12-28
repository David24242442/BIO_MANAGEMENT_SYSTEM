# Multi-Client Branching & Locked Compiled-Only Deployment Workflow

To protect your intellectual property so **only you** can modify the application, **never `git clone` your source repository onto a client's PC**. Instead, keep all source code in your private GitHub repository and deliver only a **compiled-only release ZIP** built on your developer machine.

---

## Branch Architecture (Your Private Developer Repo)

| Branch | Purpose | What Lives Here |
| :--- | :--- | :--- |
| **`feat/biotrack-v1`** *(core)* | **Core Product** — Shared features, ZKTeco drivers, and bug fixes for all companies. | Full Vue 3 + FastAPI source code. |
| **`client/template`** | **Client Release Baseline** — Clean starting point for spinning up a new company branch. | Core source + `BUILD_CLIENT_PACKAGE.bat` + `SETUP_CLIENT_SERVER.bat`. |
| **`client/<company-slug>`** *(e.g. `client/acme-ghana`)* | **Dedicated Client Branch** — Holds that specific client's branding, custom shift rules, or payroll columns. | Source code kept strictly on **your** developer machine & private GitHub. |

---

## 1. Create a Dedicated Branch for a New Client (On YOUR Dev PC)

```bash
git fetch origin
git checkout -b client/acme-ghana origin/client/template
git push -u origin client/acme-ghana
```

Make any client-specific branding or rule changes on `client/acme-ghana` without ever altering the core branch.

---

## 2. Build the Locked, Compiled-Only Client Package (On YOUR Dev PC)

Double-click **`BUILD_CLIENT_PACKAGE.bat`** (or run `python scripts/build_client_release.py --client acme-ghana`).

This generates **`releases/acme-ghana-release.zip`**, containing **ONLY compiled production artifacts**:
- `frontend-dist/` — Minified, hashed Vue 3 production bundle (no `.vue`, `.ts`, `src/`, or `package.json` — clients cannot edit the UI, and Node.js is not even needed on their PC).
- `backend/` — Compiled Python bytecode (`.pyc`) inside `app/` with all `.py` source files stripped.
- `SETUP_CLIENT_SERVER.bat` — Single-file Windows Administrator installer.
- `scripts/backup_db.py` & `deploy/xampp/.htaccess`.

---

## 3. Install on the Client's Office Windows PC (1 Click)

1. Copy **`acme-ghana-release.zip`** onto the client's server PC and extract it (e.g., to `C:\BioTrack`).
2. Right-click **`C:\BioTrack\SETUP_CLIENT_SERVER.bat`** &rarr; **"Run as administrator"**.
3. The installer automatically:
   - Detects `frontend-dist/` (**compiled-only mode**) and skips installing Node.js on the client PC.
   - Prompts for **Client Name**, **HTTP Port (`1000+`, default `1080`)**, **HTTPS Port (`1000+`, default `10443`)**, **Database Name**, and **Timezone**.
   - Checks for **XAMPP, Python 3.12, NSSM**, and Python packages — if anything is missing and offline, it **prompts you to connect to the internet** before downloading and configuring everything.
   - Tunes **XAMPP MariaDB** (auto-scaled InnoDB buffer pool, `max_connections=500`, `max_allowed_packet=256M`, `wait_timeout=28800`), **Apache `httpd`** (`ThreadsPerChild 250`, `Timeout 600`, HTTP + HTTPS VirtualHosts with auto-generated LAN SSL cert), and **PHP** (`1024M` RAM, `600s` timeout).
   - Installs **Apache2.4**, **mysql**, and **BioAttendanceBackend** as auto-starting Windows Services, opens Windows Firewall (`1080`, `10443`, `4370`), and schedules nightly backups (`C:\BioTrackBackups`).

---

## 4. Delivering Updates Later

1. On your developer PC:
   ```bash
   git checkout client/acme-ghana
   git merge origin/feat/biotrack-v1
   ```
2. Run **`BUILD_CLIENT_PACKAGE.bat`** again to produce a fresh compiled-only ZIP.
3. Replace the extracted folder on the client PC (keeping their `.env` file untouched) and re-run **`SETUP_CLIENT_SERVER.bat`** as Administrator — it preserves their database and encryption keys while upgrading the compiled UI and backend.
