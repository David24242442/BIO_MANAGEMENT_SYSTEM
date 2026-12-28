# Multi-Client Branching & One-Click Deployment Workflow

Because **BioTrack LAN** is deployed across multiple client companies, keep the core product isolated from client-specific customizations (company branding, custom payroll CSV column layouts, shift policies, or SMS sender IDs) using a clean **Core + Client Branch** strategy.

---

## Branch Architecture

| Branch | Purpose | Who Edits It |
| :--- | :--- | :--- |
| **`feat/biotrack-v1`** *(or `main` once renamed)* | **Core Product** — Bug fixes, ZKTeco driver improvements, and features shared by all companies. | Core engineering only. Never commit client-specific passwords, `.env`, or logos here. |
| **`client/template`** | **Client Deployment Baseline** — Clean starting branch containing `SETUP_CLIENT_SERVER.bat` and client-ready defaults. | Branched from core whenever a new major release is ready. |
| **`client/<company-slug>`** *(e.g. `client/acme-ghana`)* | **Dedicated Client Branch** — Holds that specific company's tailored branding, custom payroll export columns, or custom rules. | Created once per client onboarding. |

---

## 1. Onboarding a New Client Company

Run these commands once on your development machine to create an isolated branch for a new client (for example, `acme-ghana`):

```bash
git fetch origin
git checkout -b client/acme-ghana origin/client/template
git push -u origin client/acme-ghana
```

Any custom tweaks requested by **Acme Ghana** are committed **only** to `client/acme-ghana`, leaving the core branch completely untouched.

---

## 2. Installing on the Client's Office Windows PC (1 Click)

1. Clone the client's branch onto their office PC:
   ```cmd
   git clone -b client/acme-ghana https://github.com/David24242442/BIO_MANAGEMENT_SYSTEM.git C:\BioTrack
   ```
2. Right-click **`C:\BioTrack\SETUP_CLIENT_SERVER.bat`** and select **"Run as administrator"**.
3. The script automatically:
   - Prompts for **Client Name**, **HTTP Port (`1000+`, default `1080`)**, **HTTPS Port (`1000+`, default `10443`)**, **Database Name**, and **Timezone**.
   - Checks for **XAMPP, Python 3.12, Node.js LTS, NSSM**, Python packages, and Vue 3 packages — if anything is missing and the PC is offline, it **pauses and prompts you to connect to the internet** until connectivity is detected, then downloads and installs everything automatically.
   - Tunes **XAMPP MariaDB (`my.ini`)** (`innodb_buffer_pool_size` auto-scaled to 40% of host RAM up to `8G`, `max_connections=500`, `max_allowed_packet=256M`, `wait_timeout=28800`), **Apache `httpd`** (`ThreadsPerChild 250`, `Timeout 600`, `ProxyTimeout 600`, HTTP + HTTPS VirtualHosts with auto-generated 10-year LAN TLS cert), and **PHP (`php.ini`)** (`memory_limit=1024M`, `max_execution_time=600`).
   - Registers **Apache2.4**, **mysql**, and **BioAttendanceBackend** as auto-starting Windows Services (automatic power-cut recovery).
   - Opens **Windows Defender Firewall** ports (`1080`, `10443`, `4370`) and schedules nightly compressed database backups (`C:\BioTrackBackups`, 30-day retention).

---

## 3. Pushing Core Product Upgrades to Existing Clients

Whenever you release a core improvement or bug fix on the main branch, bring it into a client's branch without losing their customizations:

```bash
git checkout client/acme-ghana
git merge origin/feat/biotrack-v1
git push origin client/acme-ghana
```

Then on the client's PC, run `git pull` and re-run **`SETUP_CLIENT_SERVER.bat`** as Administrator (it safely preserves their existing `.env` encryption keys and database while rebuilding the updated Vue 3 UI and restarting services).
