"""Record an end-to-end HD demo video of UrjaWatch using Playwright + ffmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "docs"
OUTPUT_MP4 = DOCS_DIR / "demo.mp4"


def _find_browser_executable() -> str | None:
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local_app) / "ms-playwright" / "chromium-1228" / "chrome-win64" / "chrome.exe",
        Path(local_app) / "ms-playwright" / "chromium-1228" / "chrome-win" / "chrome.exe",
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return None


def _wait_http(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {url}")


def _stop_proc(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=3)
        except Exception:
            pass


def record_demo(target_url: str | None = None) -> Path:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    browser_exe = _find_browser_executable()
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is required on PATH to encode docs/demo.mp4")

    backend_proc = None
    frontend_proc = None

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp_path = Path(tmpdir)
        video_dir = tmp_path / "videos"
        video_dir.mkdir(parents=True, exist_ok=True)

        try:
            if target_url is None:
                demo_db = tmp_path / "demo_urjawatch.db"
                back_env = os.environ.copy()
                back_env["DATABASE_URL"] = f"sqlite:///{demo_db.as_posix()}"
                py_exe = str(ROOT_DIR / ".venv" / "Scripts" / "python.exe")

                backend_proc = subprocess.Popen(
                    [py_exe, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8011"],
                    cwd=str(ROOT_DIR),
                    env=back_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _wait_http("http://127.0.0.1:8011/health", timeout_s=30.0)

                front_env = os.environ.copy()
                front_env["BACKEND_PORT"] = "8011"
                vite_js = str(ROOT_DIR / "frontend" / "node_modules" / "vite" / "bin" / "vite.js")
                node_exe = shutil.which("node") or "node"
                frontend_proc = subprocess.Popen(
                    [node_exe, vite_js, "--host", "127.0.0.1", "--port", "5174"],
                    cwd=str(ROOT_DIR / "frontend"),
                    env=front_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                target_url = "http://127.0.0.1:5174/"
                _wait_http(target_url, timeout_s=30.0)

            with sync_playwright() as p:
                launch_kwargs = {"headless": True}
                if browser_exe:
                    launch_kwargs["executable_path"] = browser_exe
                browser = p.chromium.launch(**launch_kwargs)
                context = browser.new_context(
                    viewport={"width": 1440, "height": 900},
                    record_video_dir=str(video_dir),
                    record_video_size={"width": 1440, "height": 900},
                )
                page = context.new_page()

                # 1. Open live control room & observe healthy fleet
                page.goto(target_url, wait_until="networkidle")
                page.get_by_text("WS Connected").wait_for(timeout=15000)
                page.wait_for_timeout(3200)

                # Light/Dark theme showcase
                page.get_by_role("button", name="Switch to light theme").click()
                page.wait_for_timeout(1400)
                page.get_by_role("button", name="Switch to dark theme").click()
                page.wait_for_timeout(1200)

                # 2. Inject Inverter Trip on Rooftop Solar
                page.locator("#inject-site-select").select_option("rooftop_solar")
                page.locator("#inject-fault-select").select_option("inverter_trip")
                page.get_by_role("button", name="Inject Fault").click()

                # Wait for 3-tick detection, ticket creation, diagnosis card, and toast alert
                page.get_by_text("UW-1001").first.wait_for(timeout=12000)
                page.wait_for_timeout(2800)

                # 3. Scroll slightly to spotlight Diagnosis Card and toggle EN / हिंदी
                page.evaluate("window.scrollTo({ top: 320, behavior: 'smooth' })")
                page.wait_for_timeout(1200)
                page.get_by_role("button", name="हिंदी", exact=True).click()
                page.wait_for_timeout(2600)
                page.get_by_role("button", name="EN", exact=True).click()
                page.wait_for_timeout(1200)

                # 4. Trigger Technician Fix & Verify Recovery
                page.get_by_role("button", name="Apply Technician Fix & Verify").click()
                page.get_by_text("Verified Resolved").first.wait_for(timeout=12000)
                page.wait_for_timeout(2400)

                # 5. Scroll up, inject Charger Offline on EV Hub, then showcase Tickets & Timeline
                page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
                page.wait_for_timeout(1000)
                page.locator("#inject-site-select").select_option("ev_hub")
                page.locator("#inject-fault-select").select_option("charger_offline")
                page.get_by_role("button", name="Inject Fault").click()
                page.get_by_text("UW-1002").first.wait_for(timeout=12000)
                page.wait_for_timeout(2200)

                page.evaluate("window.scrollTo({ top: 760, behavior: 'smooth' })")
                page.wait_for_timeout(2800)

                video_path = page.video.path()
                context.close()
                browser.close()

            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(video_path),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "20",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(OUTPUT_MP4),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        finally:
            _stop_proc(frontend_proc)
            _stop_proc(backend_proc)

    return OUTPUT_MP4


if __name__ == "__main__":
    out = record_demo()
    size_kb = out.stat().st_size / 1024.0
    print(f"Recorded demo video: {out} ({size_kb:.1f} KB)")
