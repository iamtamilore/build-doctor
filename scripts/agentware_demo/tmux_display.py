#!/usr/bin/env python3
"""Display two live tmux panes in one full-screen X11 window."""
from __future__ import annotations

import argparse
import re
import subprocess
import tkinter as tk
from tkinter import font
from pathlib import Path


def capture(socket_name: str, target: str) -> str:
    result = subprocess.run(
        ["tmux", "-L", socket_name, "capture-pane", "-p", "-t", target],
        text=True,
        capture_output=True,
        check=False,
    )
    return result.stdout.rstrip("\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", default="build-doctor-agentware-demo")
    parser.add_argument("--main-pane", default="demo.0")
    parser.add_argument("--side-pane", default="demo.1")
    parser.add_argument("--live-log", default="")
    args = parser.parse_args()

    root = tk.Tk()
    root.title("Build Doctor Agentware Demo")
    root.configure(bg="#07111f")
    root.tk.call("tk", "scaling", 1.0)
    root.geometry("1920x1080")
    root.attributes("-fullscreen", True)

    header = tk.Label(
        root,
        text="BUILD DOCTOR  |  AGENTWARE DEVELOPER-WORKFLOW DEMO",
        bg="#07111f",
        fg="#5ee7ff",
        anchor="w",
        padx=24,
        pady=12,
        font=("DejaVu Sans", 18, "bold"),
    )
    header.pack(fill="x")

    body = tk.Frame(root, bg="#07111f")
    body.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    main_frame = tk.Frame(body, bg="#0d1b2a", highlightthickness=1, highlightbackground="#1f5f75")
    main_frame.pack(side="left", fill="both", expand=True)
    side_frame = tk.Frame(body, bg="#0d1b2a", highlightthickness=1, highlightbackground="#1f5f75")
    side_frame.pack(side="right", fill="y", padx=(14, 0))

    terminal_font = font.Font(family="DejaVu Sans Mono", size=15)
    side_font = font.Font(family="DejaVu Sans Mono", size=13)

    main_text = tk.Text(main_frame, bg="#07111f", fg="#d7e3f0", insertbackground="white", wrap="none", font=terminal_font, padx=16, pady=12, state="disabled")
    main_text.pack(fill="both", expand=True)
    side_text = tk.Text(side_frame, bg="#07111f", fg="#a9f5d0", insertbackground="white", wrap="word", font=side_font, padx=16, pady=12, width=34, state="disabled")
    side_text.pack(fill="y", expand=True)

    def update_text(widget: tk.Text, value: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def refresh() -> None:
        if args.live_log:
            try:
                live = Path(args.live_log).read_text(encoding="utf-8", errors="replace")
            except FileNotFoundError:
                live = ""
            live = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", live)
            live = "\n".join(live.splitlines()[-70:])
            update_text(main_text, live)
        else:
            update_text(main_text, capture(args.socket, args.main_pane))
        update_text(side_text, capture(args.socket, args.side_pane))
        root.after(200, refresh)

    refresh()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
