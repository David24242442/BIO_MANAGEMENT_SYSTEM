# Production On-Premise Deployment Guide (XAMPP & Docker)

This runbook covers deploying **BioTrack LAN** on your office server PC using either **Option A: XAMPP on Windows (Recommended for Windows Office PCs)** or **Option B: Docker Compose on Ubuntu Linux**.

---

## Option A: Windows Office PC with XAMPP (`Apache httpd` + `vhost` + MariaDB)

### 1. Prerequisites
- **XAMPP** installed at `C:\xampp` (Apache + MySQL/MariaDB enabled as Windows Services).
- **Python 3.12+** (`Add python.exe to PATH` checked).
- **Node.js 20+** (only needed once to build the Vue 3 static bundle).
- **NSSM** (`nssm.exe` placed in `C:\Windows\System32`) to auto-start the FastAPI + ZKTeco sync engine at Windows boot.

### 2. Create the MariaDB Database in XAMPP
1. Start **MySQL** in the XAMPP Control Panel and open `http://localhost/phpmyadmin`.
2. Create a database named `bio_attendance` with collation `utf8mb4_unicode_ci`.

### 3. Configure `.env` & Install Python Backend
```powershell
copy .env.example .env
# Edit .env:
#   DATABASE_URL="mysql+pymysql://root:@127.0.0.1:3306/bio_attendance?charset=utf8mb4"
#   Generate strong 64-hex JWT_SECRET_KEY & BIOMETRIC_MASTER_KEY
#   ENABLE_BACKGROUND_SYNC=true

cd backend
python -m venv .venv
.venv\Scripts\pip install -e .
```

### 4. Register Backend as an Auto-Start Windows Service
Run **Command Prompt as Administrator**:
```cmd
deploy\xampp\install_service.bat
```
Verify `http://127.0.0.1:8000/api/health` returns `{"status":"ok","version":"1.0.0",...}`.

### 5. Build Vue 3 SPA to `htdocs` & Enable XAMPP VirtualHost
1. Build and copy the offline Vue 3 bundle into `C:\xampp\htdocs\bio-attendance\dist`:
   ```cmd
   deploy\xampp\build_to_htdocs.bat
   ```
2. In `C:\xampp\apache\conf\httpd.conf`, uncomment these four modules:
   ```apache
   LoadModule rewrite_module modules/mod_rewrite.so
   LoadModule proxy_module modules/mod_proxy.so
   LoadModule proxy_http_module modules/mod_proxy_http.so
   LoadModule proxy_wstunnel_module modules/mod_proxy_wstunnel.so
   ```
3. Append `deploy\xampp\httpd-vhosts.conf` into `C:\xampp\apache\conf\extra\httpd-vhosts.conf`.
4. Restart **Apache** in the XAMPP Control Panel.
5. Open `http://<SERVER-LAN-IP>/` from any HR/Manager PC on the office network!

### 6. Schedule Automated Nightly Database Backups
Create a **Windows Task Scheduler** daily task at `23:30`:
```cmd
C:\path\to\BIO_MANAGEMENT_SYSTEM\backend\.venv\Scripts\python.exe C:\path\to\BIO_MANAGEMENT_SYSTEM\scripts\backup_db.py --out-dir D:\BioAttendanceBackups --keep-days 30
```

---

## Option B: Ubuntu / Debian Linux Server (Docker Compose)

```bash
cp .env.example .env
# Edit .env with strong DB_ROOT_PASSWORD, DB_PASSWORD, JWT_SECRET_KEY, and BIOMETRIC_MASTER_KEY

docker compose up -d --build
```
The Vue 3 portal, REST API, WebSocket live monitor, and ZKTeco `/iclock` push receiver are immediately live on **Port 80**.

---

## Connecting Your Standalone ZKTeco Fingerprint Terminal (K40 / K14 / LX50 / F18)

1. **Assign a Static LAN IP** on the ZKTeco keypad: `Menu -> Comm. -> Ethernet -> IP Address` (e.g., `192.168.1.201`).
2. **Set a Communication Key (`CommKey`)**: `Menu -> Comm. -> Security -> Comm Key` (e.g., `849201`), then enter the same key when registering the terminal in **ZKTeco Terminals** in the web portal.
3. **Lock the Physical Keypad**: Onboard at least one HR/IT supervisor with `ZKTeco Keypad Privilege = Terminal Admin (14)` and click **Push User to Terminal**, then enroll their finger on the device so regular staff cannot open `Menu`.
4. **Optional ADMS Push Mode** (for remote branches): On the ZKTeco keypad, open `Menu -> Comm. -> Cloud Server Setting`, enter your server's LAN IP and Port `80` (handled cleanly by XAMPP `httpd` `/iclock/`).
