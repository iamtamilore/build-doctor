#!/usr/bin/env python3
"""Render one continuous Agentware demo take and verify the resulting MP4."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import time
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PIPER = Path.home() / ".llm/tts/.venv/bin/piper"
VOICE_MODEL = Path.home() / ".llm/tts/en_US-ryan-high.onnx"
VOICE_CONFIG = Path.home() / ".llm/tts/en_US-ryan-high.onnx.json"
MAX_DURATION = 105.0
CARD_SECONDS = 5.0


def run(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=True, **kwargs)


def require_tools() -> None:
    required = ["ffmpeg", "ffprobe", "tmux", "Xvfb"]
    missing = [name for name in required if shutil.which(name) is None]
    for path in (PIPER, VOICE_MODEL, VOICE_CONFIG):
        if not path.exists():
            missing.append(str(path))
    try:
        import PIL  # noqa: F401
    except ImportError:
        missing.append("Pillow")
    if missing:
        raise SystemExit("missing required tools or voice files: " + ", ".join(missing))


def read_wav(path: Path) -> tuple[bytes, int, int, int]:
    with wave.open(str(path), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        return frames, wav.getnchannels(), wav.getsampwidth(), wav.getframerate()


def render_narration(work: Path) -> tuple[Path, Path, float, list[dict]]:
    entries = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    chunks: list[bytes] = []
    timings: list[dict] = []
    current = 0.0
    silence_seconds = 0.30
    sample_rate = 22050
    channels = 1
    sample_width = 2

    for index, entry in enumerate(entries):
        text_path = work / f"{index:02d}.txt"
        wav_path = work / f"{index:02d}.wav"
        text_path.write_text(entry["text"] + "\n", encoding="utf-8")
        run(
            str(PIPER), "--model", str(VOICE_MODEL), "--config", str(VOICE_CONFIG),
            "--input-file", str(text_path), "--output-file", str(wav_path),
        )
        frames, current_channels, current_width, current_rate = read_wav(wav_path)
        if index == 0:
            channels = current_channels
            sample_width = current_width
            sample_rate = current_rate
        if (current_channels, current_width, current_rate) != (channels, sample_width, sample_rate):
            raise SystemExit("Piper segment format changed")
        duration = len(frames) / (sample_rate * channels * sample_width)
        timings.append({"id": entry["id"], "start": current, "end": current + duration})
        chunks.append(frames)
        current += duration
        if index != len(entries) - 1:
            silence = b"\x00" * int(silence_seconds * sample_rate) * channels * sample_width
            chunks.append(silence)
            current += silence_seconds

    audio_path = work / "narration.wav"
    with wave.open(str(audio_path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(sample_width)
        wav.setframerate(sample_rate)
        wav.writeframes(b"".join(chunks))

    captions_path = work / "captions.vtt"
    lines = ["WEBVTT", ""]
    for index, (timing, entry) in enumerate(zip(timings, entries), start=1):
        lines.extend([
            f"{index}", f"{vtt_time(timing['start'])} --> {vtt_time(timing['end'])}",
            entry["text"], "",
        ])
    captions_path.write_text("\n".join(lines), encoding="utf-8")
    return audio_path, captions_path, current, timings


def vtt_time(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{milliseconds:03d}"


def action_schedule(entries: list[dict], timings: list[dict]) -> list[dict]:
    by_id = {timing["id"]: timing for timing in timings}
    cues = []
    for entry in entries:
        start = by_id[entry["id"]]["start"]
        for action in entry.get("actions", []):
            cues.append({"at": round(start + float(action.get("offset", 0.0)), 3), "action": action["action"]})
    return sorted(cues, key=lambda cue: cue["at"])


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def create_summary_card(path: Path) -> None:
    image = Image.new("RGB", (1920, 1080), "#07111f")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 72)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 38)
    small_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 27)
    draw.rounded_rectangle((95, 85, 1825, 995), radius=20, fill="#0d1b2a", outline="#1f5f75", width=3)
    draw.text((150, 145), "BUILD DOCTOR", fill="#5ee7ff", font=title_font)
    draw.text((150, 260), "Collect -> Classify -> Reproduce", fill="#d7e3f0", font=body_font)
    draw.text((150, 325), "Propose -> Verify, and Act.", fill="#d7e3f0", font=body_font)
    draw.text((150, 455), "Verified repair", fill="#a9f5d0", font=body_font)
    draw.text((150, 535), "Internal Trap-Pack: 20/20 streamed", fill="#a9f5d0", font=body_font)
    draw.text((150, 595), "13 refused | 3 held | 4 malformed", fill="#a9f5d0", font=small_font)
    draw.text((150, 655), "Process-group kill switch proved live", fill="#a9f5d0", font=body_font)
    draw.text((150, 760), "Reviewable result. No merge. Local Piper narration.", fill="#a9b5c5", font=small_font)
    image.save(path)


def render_take(
    output: Path, work: Path, audio_path: Path, captions_path: Path,
    duration: float, schedule: list[dict],
) -> Path:
    display = ":97"
    socket_name = "build-doctor-agentware-demo"
    raw_video = work / "screen.mp4"
    final_video = output
    trigger_file = work / "trigger"
    schedule_file = work / "schedule.json"
    card_path = work / "summary-card.png"
    card_video = work / "summary-card.mp4"
    schedule_file.write_text(json.dumps(schedule, indent=2) + "\n", encoding="utf-8")
    trigger_file.unlink(missing_ok=True)
    create_summary_card(card_path)

    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "1920x1080x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    ffmpeg = None
    terminal = None
    try:
        time.sleep(1.0)
        env = os.environ.copy()
        env.update({
            "BUILD_DOCTOR_DEMO_STATUS_FILE": str(ROOT / "traces/live_status.json"),
            "BUILD_DOCTOR_DEMO_TRIGGER_FILE": str(trigger_file),
            "BUILD_DOCTOR_DEMO_SCHEDULE_FILE": str(schedule_file),
            "BUILD_DOCTOR_DEMO_WORKSPACE": str(work / "workspace"),
            "BUILD_DOCTOR_DEMO_LOG_FILE": str(work / "scenario.log"),
        })
        subprocess.run(
            ["tmux", "-L", socket_name, "new-session", "-d", "-s", "demo", "-x", "1880", "-y", "980",
             "-c", str(ROOT), "bash scripts/agentware_demo/scenario.sh"],
            check=True, env=env,
        )
        subprocess.run(["tmux", "-L", socket_name, "set-option", "-g", "status", "off"], check=True)
        subprocess.run(
            ["tmux", "-L", socket_name, "split-window", "-h", "-l", "31", "-c", str(ROOT),
             f"BUILD_DOCTOR_DEMO_STATUS_FILE={ROOT / 'traces/live_status.json'} bash scripts/agentware_demo/clock_pane.sh"],
            check=True, env=env,
        )
        subprocess.run(["tmux", "-L", socket_name, "select-pane", "-t", "%0"], check=True)
        terminal = subprocess.Popen(
            ["python3", str(HERE / "tmux_display.py"), "--socket", socket_name,
             "--main-pane", "%0", "--side-pane", "%1", "--live-log", str(work / "scenario.log")],
            env={**env, "DISPLAY": display}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        # Let tmux and Tk paint before recording. This avoids the opening flash.
        time.sleep(1.0)

        ffmpeg = subprocess.Popen(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-f", "x11grab", "-draw_mouse", "0", "-framerate", "30",
             "-video_size", "1920x1080", "-i", display, "-t", f"{duration:.3f}",
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
             "-pix_fmt", "yuv420p", str(raw_video)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        time.sleep(0.25)
        trigger_file.touch()

        deadline = time.monotonic() + duration + 2
        while ffmpeg.poll() is None and time.monotonic() < deadline:
            time.sleep(0.2)
        if ffmpeg.poll() is None:
            stop_process(ffmpeg)
            raise SystemExit("screen capture timed out")
        if ffmpeg.returncode != 0:
            stderr = ffmpeg.stderr.read().decode("utf-8", errors="replace") if ffmpeg.stderr else ""
            raise SystemExit(f"screen capture failed with code {ffmpeg.returncode}: {stderr}")
        ffmpeg = None
        subprocess.run(["tmux", "-L", socket_name, "kill-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stop_process(terminal)
        terminal = None

        run(
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-loop", "1",
            "-framerate", "30", "-i", str(card_path), "-t", f"{CARD_SECONDS:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(card_video),
        )
        subtitle_filter = (
            f"subtitles={captions_path}:force_style='FontName=DejaVu Sans,FontSize=16,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BackColour=&H80000000,"
            "BorderStyle=3,Outline=1,Shadow=0,MarginV=24,Alignment=2'"
        )
        screen_seconds = duration - CARD_SECONDS
        filter_graph = (
            f"[0:v]{subtitle_filter},trim=duration={screen_seconds:.3f},setpts=PTS-STARTPTS[screen];"
            f"[1:v]trim=duration={CARD_SECONDS:.3f},setpts=PTS-STARTPTS[card];"
            "[screen][card]concat=n=2:v=1:a=0[v]"
        )
        run(
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_video), "-i", str(card_video), "-i", str(audio_path),
            "-filter_complex", filter_graph, "-map", "[v]", "-map", "2:a:0",
            "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
            "-movflags", "+faststart", str(final_video),
        )
        return final_video
    finally:
        subprocess.run(["tmux", "-L", socket_name, "kill-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stop_process(terminal)
        stop_process(ffmpeg)
        stop_process(xvfb)


def verify_video(path: Path) -> dict:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=index,codec_name,codec_type,width,height,r_frame_rate,pix_fmt,sample_rate,channels",
         "-of", "json", str(path)], check=True, text=True, capture_output=True,
    )
    data = json.loads(probe.stdout)
    video = next(stream for stream in data["streams"] if stream["codec_type"] == "video")
    audio = next(stream for stream in data["streams"] if stream["codec_type"] == "audio")
    duration = float(data["format"]["duration"])
    checks = {
        "width": video.get("width") == 1920,
        "height": video.get("height") == 1080,
        "fps": video.get("r_frame_rate") == "30/1",
        "video_codec": video.get("codec_name") == "h264",
        "pixel_format": video.get("pix_fmt") == "yuv420p",
        "audio_codec": audio.get("codec_name") == "aac",
        "duration_at_most_105": duration < MAX_DURATION,
        "duration_at_least_30": duration >= 30.0,
    }
    if not all(checks.values()):
        raise SystemExit(f"video verification failed: {checks}; probe={data}")
    return {"path": str(path), "duration_seconds": duration, "checks": checks, "probe": data}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "submission/demo/build-doctor-agentware.mp4")
    parser.add_argument("--work", type=Path, default=Path("/tmp/opencode/build-doctor-agentware-demo"))
    parser.add_argument("--duration", type=float, default=0.0)
    args = parser.parse_args()
    require_tools()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    entries = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    audio_path, captions_path, narration_duration, timings = render_narration(args.work)
    duration = max(args.duration, narration_duration + CARD_SECONDS)
    if duration >= MAX_DURATION:
        raise SystemExit(f"take would exceed the Agentware limit: {duration:.3f}s")
    schedule = action_schedule(entries, timings)
    video_path = render_take(args.output, args.work, audio_path, captions_path, duration, schedule)
    verification = verify_video(video_path)
    (args.output.parent / "verification.json").write_text(json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(verification, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
