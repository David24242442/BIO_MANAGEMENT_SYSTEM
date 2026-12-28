#!/usr/bin/env python3
"""Commercial Client Release Packager (Developer Machine Tool).

Builds a locked, compiled-only deployment package for a client office PC so
NO Vue 3 source files (.vue/.ts) and NO readable Python business-logic (.py)
source files are ever placed on the client's server.

What goes into the generated client package (`releases/<client>-release.zip`):
  - `SETUP_CLIENT_SERVER.bat`    (1-click Windows Admin installer; detects pre-built mode & skips Node.js!)
  - `frontend-dist/`             (Minified, hashed production Vite bundle + Apache .htaccess)
  - `backend/`                   (Bytecode-compiled `.pyc` modules inside `app/` + `pyproject.toml`, NO `.py` source in `app/`)
  - `deploy/xampp/.htaccess`
  - `scripts/backup_db.py`
  - `.env.example`

Usage (on YOUR developer PC):
  python scripts/build_client_release.py --client acme-ghana
"""

from __future__ import annotations

import argparse
import compileall
import shutil
import subprocess
import zipfile
from pathlib import Path


def _build_frontend_dist(frontend_dir: Path, skip_npm_build: bool) -> Path:
    dist_dir = frontend_dir / "dist"
    if not skip_npm_build:
        npm_cmd = shutil.which("npm") or shutil.which("npm.cmd")
        if not npm_cmd:
            raise RuntimeError("Node.js / npm is required on your developer PC to compile the Vue 3 production build.")
        if not (frontend_dir / "node_modules").is_dir():
            print("[1/4] Installing Vue 3 dependencies on developer PC...")
            subprocess.run([npm_cmd, "install"], cwd=str(frontend_dir), check=True)
        print("[2/4] Compiling minified Vue 3 production bundle (frontend/dist)...")
        subprocess.run([npm_cmd, "run", "build:fast"], cwd=str(frontend_dir), check=True)

    if not dist_dir.is_dir():
        raise FileNotFoundError(
            f"Compiled frontend bundle not found at {dist_dir}. Run without --skip-frontend-build on your dev PC."
        )
    return dist_dir


def _copy_and_compile_backend(backend_src: Path, backend_dest: Path, strip_py_source: bool) -> None:
    app_dest = backend_dest / "app"
    shutil.copytree(
        backend_src / "app",
        app_dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    shutil.copy2(backend_src / "pyproject.toml", backend_dest / "pyproject.toml")

    if strip_py_source:
        # Compile all app/**/*.py into legacy-layout .pyc files alongside each module, then strip .py source files
        ok = compileall.compile_dir(str(app_dest), force=True, legacy=True, quiet=1, optimize=2)
        if not ok:
            raise RuntimeError("Failed to compile backend Python modules into bytecode.")
        for py_file in app_dest.rglob("*.py"):
            py_file.unlink()


def build_client_release(
    repo_root: Path,
    client_slug: str,
    *,
    skip_frontend_build: bool = False,
    strip_backend_source: bool = True,
) -> Path:
    releases_root = repo_root / "releases"
    stage_dir = releases_root / f"{client_slug}-release"
    zip_path = releases_root / f"{client_slug}-release.zip"

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    # 1. Minified Vue 3 frontend-dist/ (NO src/, NO .vue, NO .ts, NO package.json!)
    dist_src = _build_frontend_dist(repo_root / "frontend", skip_npm_build=skip_frontend_build)
    frontend_dest = stage_dir / "frontend-dist"
    shutil.copytree(dist_src, frontend_dest)
    shutil.copy2(repo_root / "deploy" / "xampp" / ".htaccess", frontend_dest / ".htaccess")

    # 2. Bytecode-compiled backend/ (NO readable app/**/*.py source code!)
    print("[3/4] Packaging compiled backend (bytecode-only .pyc)...")
    _copy_and_compile_backend(repo_root / "backend", stage_dir / "backend", strip_py_source=strip_backend_source)

    # 3. Installer, .htaccess, backup script, and .env.example
    shutil.copy2(repo_root / "SETUP_CLIENT_SERVER.bat", stage_dir / "SETUP_CLIENT_SERVER.bat")
    shutil.copy2(repo_root / ".env.example", stage_dir / ".env.example")

    (stage_dir / "deploy" / "xampp").mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo_root / "deploy" / "xampp" / ".htaccess", stage_dir / "deploy" / "xampp" / ".htaccess")

    (stage_dir / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo_root / "scripts" / "backup_db.py", stage_dir / "scripts" / "backup_db.py")

    # 4. Compress into single client-ready ZIP archive
    print(f"[4/4] Creating client distribution archive: {zip_path} ...")
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(stage_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(stage_dir))

    print(f"[OK] Compiled-only client package ready: {zip_path}")
    return zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a compiled-only BioTrack LAN release package for a client PC")
    parser.add_argument("--client", required=True, help="Client slug (e.g. acme-ghana)")
    parser.add_argument(
        "--skip-frontend-build",
        action="store_true",
        help="Reuse existing frontend/dist without running npm build",
    )
    parser.add_argument(
        "--keep-backend-py",
        action="store_true",
        help="Keep readable .py files in backend/app (default strips .py and ships compiled .pyc only)",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    build_client_release(
        repo_root,
        args.client.strip().lower().replace(" ", "-"),
        skip_frontend_build=args.skip_frontend_build,
        strip_backend_source=not args.keep_backend_py,
    )


if __name__ == "__main__":
    main()
