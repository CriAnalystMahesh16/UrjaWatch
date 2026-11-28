"""Generate voiced HD explainer videos for every UrjaWatch feature + full narrated demo + 3 screenshots."""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Tuple
from urllib.request import urlopen

import edge_tts
from playwright.sync_api import Page, sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "docs"
VIDEOS_DIR = DOCS_DIR / "videos"
SHOTS_DIR = DOCS_DIR / "screenshots"

DEFAULT_VOICE = "en-IN-NeerjaNeural"


@dataclass
class VoiceCue:
    text: str
    start_ms: int = 0
    audio_path: Path | None = None
    duration_s: float = 0.0


SCENARIO_SCRIPTS = {
    "01_live_fleet_telemetry": [
        "Welcome to UrjaWatch, an autonomous O and M control room for distributed solar, battery storage, and EV charging sites.",
        "Telemetry streams live over WebSocket at sixty X speed, comparing actual output against a clear-sky expected curve built from irradiance, temperature, and site capacity.",
        "At the top, live KPIs track energy lost, CO2 avoided using a configurable zero point seven one emission factor, open faults, and accessible dark and light themes.",
    ],
    "02_hybrid_anomaly_detection": [
        "To test anomaly detection on demand, we inject an inverter trip on Demo Rooftop Solar Site A.",
        "Our hybrid detector combines three consecutive residual breaches over fifteen percent with scikit-learn Isolation Forest scoring, pinning exact fault start time with zero false alarms.",
    ],
    "03_ai_diagnosis_bilingual": [
        "Only when an anomaly fires, UrjaWatch sends thirty compact readings, active alarms, and weather context to Gemini with Pydantic schema validation, retry, and deterministic fallback.",
        "The fault card quantifies lost kilowatt hours, rupees, and CO2, lists numbered technician steps, logs token latency, and toggles cleanly between English and Hindi for field teams.",
    ],
    "04_tickets_whatsapp_alerts": [
        "Watch UrjaWatch handle string faults, EV charger offline events, and battery thermal degradation simultaneously across all sites in the fleet.",
        "Each fault auto-creates a prioritized SQLite ticket, fires live mock WhatsApp and SMS technician toasts, and logs every pipeline timestamp and token count.",
    ],
    "05_fix_verification_loop": [
        "Once field engineers resolve the issue, clicking Recover Site restores generation back toward the clear-sky expected curve.",
        "After three consecutive healthy ticks above ninety-two percent of expected power, UrjaWatch automatically closes the ticket as Verified Resolved and sends a confirmation alert.",
    ],
    "full_demo": [
        "UrjaWatch monitors distributed solar, battery, and EV charger sites in real time with a clear-sky baseline and dark or light theme support.",
        "When we inject an inverter trip, hybrid threshold and Isolation Forest detection flags the drop and raises ticket U W 1001 within seconds.",
        "AI diagnosis quantifies kWh, rupee, and CO2 losses, recommends repair steps, and switches seamlessly between English and Hindi.",
        "Applying the repair verifies recovery back to the expected curve and automatically marks the ticket Verified Resolved.",
        "Every fault type, including module soiling, triggers mock WhatsApp and SMS dispatches, full ticket tracking, and timestamped pipeline logs.",
    ],
}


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
            time.sleep(0.35)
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


def _probe_duration(ffprobe_bin: str | None, ffmpeg_bin: str, audio_path: Path) -> float:
    if ffprobe_bin:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return float(res.stdout.strip())
    res = subprocess.run([ffmpeg_bin, "-i", str(audio_path)], capture_output=True, text=True)
    for line in res.stderr.splitlines():
        if "Duration:" in line:
            part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            h, m, s = part.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 4.0


async def _synthesize_cues(cues: List[VoiceCue], out_dir: Path, voice: str = DEFAULT_VOICE) -> None:
    for idx, cue in enumerate(cues):
        out_mp3 = out_dir / f"cue_{idx:02d}.mp3"
        communicate = edge_tts.Communicate(cue.text, voice=voice)
        await communicate.save(str(out_mp3))
        cue.audio_path = out_mp3


def synthesize_all(cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, texts in SCENARIO_SCRIPTS.items():
        cue_dir = cache_dir / f"{name}_audio"
        cue_dir.mkdir(parents=True, exist_ok=True)
        cues = [VoiceCue(text=t) for t in texts]
        print(f"[{name}] Synthesizing {len(texts)} neural voice cues...")
        asyncio.run(_synthesize_cues(cues, cue_dir))


def _mux_video_and_audio(
    ffmpeg_bin: str,
    raw_webm: Path,
    cues: List[VoiceCue],
    output_mp4: Path,
) -> None:
    cmd = [ffmpeg_bin, "-y", "-i", str(raw_webm)]
    for cue in cues:
        assert cue.audio_path is not None
        cmd.extend(["-i", str(cue.audio_path)])

    filter_parts = []
    mix_labels = []
    for i, cue in enumerate(cues):
        inp_idx = i + 1
        delay = max(0, cue.start_ms)
        label = f"a{i}"
        filter_parts.append(f"[{inp_idx}:a]adelay={delay}|{delay}[{label}]")
        mix_labels.append(f"[{label}]")

    filter_complex = (
        ";".join(filter_parts)
        + f";{''.join(mix_labels)}amix=inputs={len(cues)}:duration=longest:normalize=0,volume=1.15[aout]"
    )

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
    )
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class CueRunner:
    """Runs Playwright steps synchronized against voice cue durations."""

    def __init__(self, page: Page, cues: List[VoiceCue]) -> None:
        self.page = page
        self.cues = cues
        self.t0 = time.perf_counter()

    def play_cue(self, idx: int, action: Callable[[], None] | None = None, tail_pad_s: float = 0.65) -> None:
        cue = self.cues[idx]
        cue.start_ms = int((time.perf_counter() - self.t0) * 1000.0)
        step_t0 = time.perf_counter()
        if action is not None:
            action()
        elapsed = time.perf_counter() - step_t0
        remaining = max(0.25, (cue.duration_s + tail_pad_s) - elapsed)
        self.page.wait_for_timeout(int(remaining * 1000))


def _record_scenario(
    name: str,
    target_url: str,
    output_mp4: Path,
    texts: List[str],
    scenario_fn: Callable[[Page, CueRunner], None],
    browser_exe: str | None,
    ffmpeg_bin: str,
    ffprobe_bin: str | None,
    cache_dir: Path,
    work_dir: Path,
) -> Path:
    cues = [VoiceCue(text=t) for t in texts]
    cue_dir = cache_dir / f"{name}_audio"
    cue_dir.mkdir(parents=True, exist_ok=True)
    expected_files = [cue_dir / f"cue_{i:02d}.mp3" for i in range(len(cues))]
    if not all(p.exists() for p in expected_files):
        print(f"[{name}] Synthesizing {len(texts)} neural voice cues...")
        asyncio.run(_synthesize_cues(cues, cue_dir))
    else:
        for i, cue in enumerate(cues):
            cue.audio_path = expected_files[i]

    for cue in cues:
        assert cue.audio_path is not None
        cue.duration_s = _probe_duration(ffprobe_bin, ffmpeg_bin, cue.audio_path)

    video_dir = work_dir / f"{name}_video"
    video_dir.mkdir(parents=True, exist_ok=True)

    print(f"[{name}] Recording browser walkthrough...")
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
        page.goto(target_url, wait_until="networkidle")
        page.get_by_text("WS Connected").wait_for(timeout=15000)
        runner = CueRunner(page, cues)
        scenario_fn(page, runner)
        page.wait_for_timeout(900)
        raw_webm = Path(page.video.path())
        context.close()
        browser.close()

    print(f"[{name}] Muxing H.264 + AAC voiceover -> {output_mp4.name}")
    _mux_video_and_audio(ffmpeg_bin, raw_webm, cues, output_mp4)
    return output_mp4


def _start_ephemeral_stack(port_api: int, port_ui: int, tmp_dir: Path) -> Tuple[subprocess.Popen, subprocess.Popen, str]:
    db_file = tmp_dir / f"urja_{port_api}.db"
    back_env = os.environ.copy()
    back_env["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    py_exe = str(ROOT_DIR / ".venv" / "Scripts" / "python.exe")
    backend_proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port_api)],
        cwd=str(ROOT_DIR),
        env=back_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _wait_http(f"http://127.0.0.1:{port_api}/health", timeout_s=30.0)

    front_env = os.environ.copy()
    front_env["BACKEND_PORT"] = str(port_api)
    vite_js = str(ROOT_DIR / "frontend" / "node_modules" / "vite" / "bin" / "vite.js")
    node_exe = shutil.which("node") or "node"
    frontend_proc = subprocess.Popen(
        [node_exe, vite_js, "--host", "127.0.0.1", "--port", str(port_ui)],
        cwd=str(ROOT_DIR / "frontend"),
        env=front_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port_ui}/"
    _wait_http(url, timeout_s=30.0)
    return backend_proc, frontend_proc, url


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate voiced UrjaWatch feature explainer videos.")
    parser.add_argument("--tts-only", action="store_true", help="Only synthesize TTS voice clips into cache-dir.")
    parser.add_argument("--render-only", action="store_true", help="Only render videos using cached TTS clips.")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "urjawatch_tts_cache",
        help="Directory to store synthesized voice MP3 clips.",
    )
    args = parser.parse_args()

    if args.tts_only:
        synthesize_all(args.cache_dir)
        print(f"TTS cache ready in {args.cache_dir}")
        return

    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)

    browser_exe = _find_browser_executable()
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg must be on PATH")

    generated: List[Path] = []
    cache_dir = args.cache_dir
    if not args.render_only:
        synthesize_all(cache_dir)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        work_dir = Path(tmpdir)

        b1, f1, url1 = _start_ephemeral_stack(8012, 5175, work_dir)
        try:
            def feat1(page: Page, r: CueRunner) -> None:
                r.play_cue(0, lambda: page.wait_for_timeout(1200))
                r.play_cue(
                    1,
                    lambda: (
                        page.get_by_role("button", name="Demo Utility Solar Plant (Site B)").click(),
                        page.wait_for_timeout(1200),
                        page.get_by_role("button", name="Demo Fast EV Hub (Site C)").click(),
                        page.wait_for_timeout(1200),
                        page.get_by_role("button", name="Demo Rooftop Solar (Site A)").click(),
                    ),
                )
                r.play_cue(
                    2,
                    lambda: (
                        page.get_by_role("button", name="Switch to light theme").click(),
                        page.wait_for_timeout(1600),
                        page.get_by_role("button", name="Switch to dark theme").click(),
                        page.wait_for_timeout(700),
                        page.screenshot(path=str(SHOTS_DIR / "dashboard.png")),
                    ),
                )

            generated.append(
                _record_scenario(
                    "01_live_fleet_telemetry",
                    url1,
                    VIDEOS_DIR / "01_live_fleet_telemetry.mp4",
                    SCENARIO_SCRIPTS["01_live_fleet_telemetry"],
                    feat1,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )

            def feat2(page: Page, r: CueRunner) -> None:
                def inject_trip() -> None:
                    page.locator("#inject-site-select").select_option("rooftop_solar")
                    page.locator("#inject-fault-select").select_option("inverter_trip")
                    page.get_by_role("button", name="Inject Fault").click()

                r.play_cue(0, inject_trip)
                r.play_cue(1, lambda: page.get_by_text("UW-1001").first.wait_for(timeout=12000))

            generated.append(
                _record_scenario(
                    "02_hybrid_anomaly_detection",
                    url1,
                    VIDEOS_DIR / "02_hybrid_anomaly_detection.mp4",
                    SCENARIO_SCRIPTS["02_hybrid_anomaly_detection"],
                    feat2,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )

            def feat3(page: Page, r: CueRunner) -> None:
                def focus_diagnosis() -> None:
                    page.evaluate("window.scrollTo({ top: 330, behavior: 'smooth' })")
                    page.wait_for_timeout(800)

                def toggle_hindi() -> None:
                    page.get_by_role("button", name="हिंदी", exact=True).click()
                    page.wait_for_timeout(1200)
                    page.screenshot(path=str(SHOTS_DIR / "fault_diagnosis.png"))

                r.play_cue(0, focus_diagnosis)
                r.play_cue(1, toggle_hindi)

            generated.append(
                _record_scenario(
                    "03_ai_diagnosis_bilingual",
                    url1,
                    VIDEOS_DIR / "03_ai_diagnosis_bilingual.mp4",
                    SCENARIO_SCRIPTS["03_ai_diagnosis_bilingual"],
                    feat3,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )

            def feat4(page: Page, r: CueRunner) -> None:
                def inject_multiple() -> None:
                    for site_id, fault in [
                        ("solar_plant", "string_fault"),
                        ("ev_hub", "charger_offline"),
                        ("microgrid", "battery_degradation"),
                    ]:
                        page.locator("#inject-site-select").select_option(site_id)
                        page.locator("#inject-fault-select").select_option(fault)
                        page.get_by_role("button", name="Inject Fault").click()
                        page.wait_for_timeout(900)
                    page.get_by_text("UW-1004").first.wait_for(timeout=15000)

                def inspect_tickets_and_alerts() -> None:
                    page.evaluate("window.scrollTo({ top: 680, behavior: 'smooth' })")
                    page.wait_for_timeout(900)
                    page.screenshot(path=str(SHOTS_DIR / "ticket_alert.png"))

                r.play_cue(0, inject_multiple)
                r.play_cue(1, inspect_tickets_and_alerts)

            generated.append(
                _record_scenario(
                    "04_tickets_whatsapp_alerts",
                    url1,
                    VIDEOS_DIR / "04_tickets_whatsapp_alerts.mp4",
                    SCENARIO_SCRIPTS["04_tickets_whatsapp_alerts"],
                    feat4,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )

            def feat5(page: Page, r: CueRunner) -> None:
                def apply_fix() -> None:
                    page.locator("#inject-site-select").select_option("rooftop_solar")
                    page.get_by_role("button", name="Recover Site").click()
                    page.wait_for_timeout(1000)
                    page.locator("#inject-site-select").select_option("microgrid")
                    page.get_by_role("button", name="Recover Site").click()

                def wait_verified() -> None:
                    page.get_by_text("Verified").first.wait_for(timeout=15000)
                    page.evaluate("window.scrollTo({ top: 680, behavior: 'smooth' })")

                r.play_cue(0, apply_fix)
                r.play_cue(1, wait_verified)

            generated.append(
                _record_scenario(
                    "05_fix_verification_loop",
                    url1,
                    VIDEOS_DIR / "05_fix_verification_loop.mp4",
                    SCENARIO_SCRIPTS["05_fix_verification_loop"],
                    feat5,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )
        finally:
            _stop_proc(f1)
            _stop_proc(b1)

        b2, f2, url2 = _start_ephemeral_stack(8013, 5176, work_dir)
        try:
            def full_demo(page: Page, r: CueRunner) -> None:
                r.play_cue(
                    0,
                    lambda: (
                        page.wait_for_timeout(1000),
                        page.get_by_role("button", name="Switch to light theme").click(),
                        page.wait_for_timeout(1200),
                        page.get_by_role("button", name="Switch to dark theme").click(),
                    ),
                )
                r.play_cue(
                    1,
                    lambda: (
                        page.locator("#inject-site-select").select_option("rooftop_solar"),
                        page.locator("#inject-fault-select").select_option("inverter_trip"),
                        page.get_by_role("button", name="Inject Fault").click(),
                        page.get_by_text("UW-1001").first.wait_for(timeout=12000),
                    ),
                )
                r.play_cue(
                    2,
                    lambda: (
                        page.evaluate("window.scrollTo({ top: 320, behavior: 'smooth' })"),
                        page.wait_for_timeout(900),
                        page.get_by_role("button", name="हिंदी", exact=True).click(),
                        page.wait_for_timeout(2000),
                        page.get_by_role("button", name="EN", exact=True).click(),
                    ),
                )
                r.play_cue(
                    3,
                    lambda: (
                        page.get_by_role("button", name="Apply Technician Fix & Verify").click(),
                        page.get_by_text("Verified Resolved").first.wait_for(timeout=12000),
                    ),
                )
                r.play_cue(
                    4,
                    lambda: (
                        page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })"),
                        page.wait_for_timeout(600),
                        page.locator("#inject-site-select").select_option("solar_plant"),
                        page.locator("#inject-fault-select").select_option("soiling"),
                        page.get_by_role("button", name="Inject Fault").click(),
                        page.get_by_text("UW-1002").first.wait_for(timeout=12000),
                        page.evaluate("window.scrollTo({ top: 720, behavior: 'smooth' })"),
                    ),
                )

            generated.append(
                _record_scenario(
                    "full_demo",
                    url2,
                    DOCS_DIR / "demo.mp4",
                    SCENARIO_SCRIPTS["full_demo"],
                    full_demo,
                    browser_exe,
                    ffmpeg_bin,
                    ffprobe_bin,
                    cache_dir,
                    work_dir,
                )
            )
        finally:
            _stop_proc(f2)
            _stop_proc(b2)

    print("All explainer videos and screenshots generated:")
    for path in generated:
        print(f"  - {path} ({path.stat().st_size / 1024.0:.1f} KB)")


if __name__ == "__main__":
    main()
