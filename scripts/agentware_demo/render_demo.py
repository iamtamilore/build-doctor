#!/usr/bin/env python3
"""Render one continuous Agentware demo take and verify the resulting MP4."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PIPER = Path.home() / ".llm/tts/.venv/bin/piper"
VOICE_MODEL = Path.home() / ".llm/tts/en_US-ryan-high.onnx"
VOICE_CONFIG = Path.home() / ".llm/tts/en_US-ryan-high.onnx.json"


def run(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=True, **kwargs)


def require_tools() -> None:
    required = ["ffmpeg", "ffprobe", "tmux", "Xvfb"]
    missing = [name for name in required if shutil.which(name) is None]
    for path in (PIPER, VOICE_MODEL, VOICE_CONFIG):
        if not path.exists():
            missing.append(str(path))
    if missing:
        raise SystemExit("missing required tools or voice files: " + ", ".join(missing))


def read_wav(path: Path) -> tuple[bytes, int, int, int]:
    with wave.open(str(path), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        return frames, wav.getnchannels(), wav.getsampwidth(), wav.getframerate()


def render_narration(work: Path) -> tuple[Path, Path, float]:
    entries = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    chunks: list[bytes] = []
    timings: list[tuple[float, float, str]] = []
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
            str(PIPER),
            "--model", str(VOICE_MODEL),
            "--config", str(VOICE_CONFIG),
            "--input-file", str(text_path),
            "--output-file", str(wav_path),
        )
        frames, current_channels, current_width, current_rate = read_wav(wav_path)
        if index == 0:
            channels = current_channels
            sample_width = current_width
            sample_rate = current_rate
        if (current_channels, current_width, current_rate) != (channels, sample_width, sample_rate):
            raise SystemExit("Piper segment format changed")
        duration = len(frames) / (sample_rate * channels * sample_width)
        timings.append((current, current + duration, entry["text"]))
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
    for index, (start, end, text) in enumerate(timings, start=1):
        lines.extend([
            f"{index}",
            f"{vtt_time(start)} --> {vtt_time(end)}",
            text,
            "",
        ])
    captions_path.write_text("\n".join(lines), encoding="utf-8")
    return audio_path, captions_path, current


def vtt_time(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{milliseconds:03d}"


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def render_take(output: Path, work: Path, audio_path: Path, captions_path: Path, duration: int) -> Path:
    display = ":97"
    socket_name = "build-doctor-agentware-demo"
    raw_video = work / "screen.mp4"
    final_video = output

    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "1920x1080x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ffmpeg = None
    terminal = None
    try:
        time.sleep(1.0)
        ffmpeg = subprocess.Popen(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "x11grab", "-framerate", "30", "-video_size", "1920x1080", "-i", display,
                "-t", str(duration), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", str(raw_video),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        env = os.environ.copy()
        env["BUILD_DOCTOR_DEMO_STATUS_FILE"] = str(ROOT / "traces/live_status.json")
        subprocess.run(
            ["tmux", "-L", socket_name, "new-session", "-d", "-s", "demo", "-x", "1880", "-y", "980", "-c", str(ROOT), "bash scripts/agentware_demo/scenario.sh"],
            check=True,
            env=env,
        )
        subprocess.run(["tmux", "-L", socket_name, "set-option", "-g", "status", "off"], check=True)
        subprocess.run(
            [
                "tmux", "-L", socket_name, "split-window", "-h", "-l", "31", "-c", str(ROOT),
                f"BUILD_DOCTOR_DEMO_STATUS_FILE={ROOT / 'traces/live_status.json'} bash scripts/agentware_demo/clock_pane.sh",
            ],
            check=True,
            env=env,
        )
        subprocess.run(["tmux", "-L", socket_name, "select-pane", "-t", "demo.0"], check=True)
        time.sleep(1.0)

        terminal = subprocess.Popen(
            [
                "python3", str(HERE / "tmux_display.py"),
                "--socket", socket_name,
                "--main-pane", "demo.0",
                "--side-pane", "demo.1",
            ],
            env={**env, "DISPLAY": display},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        time.sleep(duration + 1)
        if ffmpeg.poll() is not None:
            return_code = ffmpeg.returncode
            stderr = ffmpeg.stderr.read().decode("utf-8", errors="replace") if ffmpeg.stderr else ""
            if return_code != 0:
                raise SystemExit(f"screen capture failed with code {return_code}: {stderr}")
        subprocess.run(["tmux", "-L", socket_name, "kill-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stop_process(terminal)
        terminal = None
        stop_process(ffmpeg)
        ffmpeg = None

        subtitle_filter = (
            f"subtitles={captions_path}:force_style='FontName=DejaVu Sans,FontSize=16,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BackColour=&H80000000,"
            "BorderStyle=3,Outline=1,Shadow=0,MarginV=24,Alignment=2'"
        )
        run(
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_video), "-i", str(audio_path),
            "-vf", subtitle_filter,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart",
            "-shortest", str(final_video),
        )
        return final_video
    finally:
        subprocess.run(["tmux", "-L", socket_name, "kill-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stop_process(terminal)
        stop_process(ffmpeg)
        stop_process(xvfb)


def verify_video(path: Path) -> dict:
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=index,codec_name,codec_type,width,height,r_frame_rate,pix_fmt,sample_rate,channels",
            "-of", "json", str(path),
        ],
        check=True,
        text=True,
        capture_output=True,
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
        "duration_at_most_180": duration <= 180.0,
        "duration_at_least_30": duration >= 30.0,
    }
    if not all(checks.values()):
        raise SystemExit(f"video verification failed: {checks}; probe={data}")
    return {"path": str(path), "duration_seconds": duration, "checks": checks, "probe": data}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "submission/demo/build-doctor-agentware.mp4")
    parser.add_argument("--work", type=Path, default=Path("/tmp/opencode/build-doctor-agentware-demo"))
    parser.add_argument("--duration", type=int, default=85)
    args = parser.parse_args()
    require_tools()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    audio_path, captions_path, narration_duration = render_narration(args.work)
    duration = max(args.duration, int(narration_duration + 5))
    if duration > 180:
        raise SystemExit(f"take would exceed the Agentware limit: {duration}s")
    video_path = render_take(args.output, args.work, audio_path, captions_path, duration)
    verification = verify_video(video_path)
    (args.output.parent / "verification.json").write_text(json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(verification, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
