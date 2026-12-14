from __future__ import annotations

import os
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from tkinter import messagebox

from .calibration import calibrate
from .config import AppConfig
from .launcher import _app_dir, _resource
from .runner import run
from .stats import PlayerStats

BG = "#101621"
PANEL = "#1b2638"
TEXT = "#f3f6fc"
MUTED = "#acb9cc"
ACCENT = "#6de6bf"


class Dashboard:
    def __init__(self, root: tk.Tk, config_path: Path):
        self.root = root
        self.config_path = config_path
        self.events: SimpleQueue[PlayerStats | Exception | None] = SimpleQueue()
        self.stop = Event()
        self.worker: Thread | None = None
        self.started_at: float | None = None
        self.elapsed = 0
        self.closing = False
        self.stats = PlayerStats("Ready")
        self.values: dict[str, tk.StringVar] = {}
        root.title("NES Tetris Autopilot")
        root.configure(bg=BG)
        root.geometry("570x485")
        root.minsize(540, 475)
        root.protocol("WM_DELETE_WINDOW", self.close)

        body = tk.Frame(root, bg=BG, padx=24, pady=20)
        body.pack(expand=True, fill="both")
        tk.Label(body, text="Tetris Autopilot", font=("Segoe UI", 22, "bold"),
                 fg=TEXT, bg=BG).pack(anchor="w")
        self.status = tk.StringVar(value=self.stats.status)
        tk.Label(body, textvariable=self.status, font=("Segoe UI", 10),
                 fg=ACCENT, bg=BG).pack(anchor="w", pady=(2, 14))

        self.row(body, ("Score", "Lines", "Level"), primary=True)
        self.row(body, ("Singles", "Doubles", "Triples", "Tetrises", "Tetris rate"))
        self.detail = tk.StringVar(value="Piece —     Next —     Time 00:00")
        tk.Label(body, textvariable=self.detail, bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(anchor="w", pady=(11, 11))

        controls = tk.Frame(body, bg=BG)
        controls.pack(fill="x")
        self.start_button = self.button(controls, "Start", self.start, ACCENT, BG)
        self.stop_button = self.button(controls, "Stop", self.request_stop, PANEL, TEXT)
        self.stop_button.configure(state="disabled")
        self.calibrate_button = self.button(controls, "Calibrate", self.calibrate, PANEL, TEXT)
        self.button(controls, "Videos", self.open_videos, PANEL, TEXT)
        self.record_video = tk.BooleanVar(value=True)
        self.record_button = tk.Checkbutton(body, text="Record gameplay on Start", variable=self.record_video,
                                            bg=BG, fg=TEXT, activebackground=BG, activeforeground=TEXT,
                                            selectcolor=PANEL, font=("Segoe UI", 10))
        self.record_button.pack(anchor="w", pady=(8, 1))
        self.video_status = tk.StringVar(value="Video only · Saved under recordings")
        tk.Label(body, textvariable=self.video_status, bg=BG, fg=MUTED, font=("Segoe UI", 9),
                 justify="left", wraplength=485).pack(anchor="w")
        tk.Label(body, text="Keep FCEUX visible and focused. Esc stops the bot and saves the video.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(10, 0))
        root.after(80, self.poll)

    def row(self, parent: tk.Widget, names: tuple[str, ...], *, primary: bool = False) -> None:
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(0, 8))
        for column, name in enumerate(names):
            row.columnconfigure(column, weight=1, uniform="card")
            card = tk.Frame(row, bg=PANEL, padx=12, pady=8)
            card.grid(row=0, column=column, padx=(0, 6) if column < len(names) - 1 else 0, sticky="nsew")
            self.values[name] = tk.StringVar(value="—" if primary else "0")
            tk.Label(card, text=name, fg=MUTED, bg=PANEL,
                     font=("Segoe UI", 10)).pack(anchor="w")
            tk.Label(card, textvariable=self.values[name], bg=PANEL,
                     fg=ACCENT if name.startswith("Tetris") else TEXT,
                     font=("Segoe UI", 21 if primary else 18, "bold")).pack(anchor="w")

    @staticmethod
    def button(parent: tk.Widget, label: str, action, bg: str, fg: str) -> tk.Button:
        button = tk.Button(parent, text=label, command=action, bg=bg, fg=fg,
                           activebackground=bg, activeforeground=fg, disabledforeground=MUTED,
                           font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=4)
        button.pack(side="left", padx=(0, 8))
        return button

    def load_config(self) -> AppConfig:
        path = self.config_path if self.config_path.exists() else _resource("config.example.yaml")
        return AppConfig.load(path)

    def calibrate(self) -> None:
        self.root.withdraw()
        try:
            calibrate(self.load_config(), self.config_path)
            self.status.set("Calibration saved")
        except Exception as error:
            self.root.deiconify()
            messagebox.showerror("Calibration", str(error), parent=self.root)
        finally:
            self.root.deiconify()

    def start(self) -> None:
        try:
            config = self.load_config()
            if config.board is None:
                self.calibrate()
                return
        except Exception as error:
            messagebox.showerror("Configuration", str(error), parent=self.root)
            return
        self.stop.clear()
        self.stats = PlayerStats("Starting · Focus FCEUX")
        self.started_at = time.monotonic()
        self.elapsed = 0
        self.start_button.configure(state="disabled")
        self.calibrate_button.configure(state="disabled")
        self.record_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.worker = Thread(target=self.play, args=(config, self.record_video.get()), name="autopilot")
        self.worker.start()

    def play(self, config: AppConfig, record_video: bool) -> None:
        try:
            run(config, stop=self.stop, publish=self.events.put, record_video=record_video)
        except Exception as error:
            self.events.put(error)
        finally:
            self.events.put(None)

    def request_stop(self) -> None:
        self.stop.set()
        self.status.set("Stopping")
        self.stop_button.configure(state="disabled")

    def close(self) -> None:
        if self.worker is None:
            self.root.destroy()
        else:
            self.closing = True
            self.request_stop()

    def open_videos(self) -> None:
        folder = self.config_path.parent / "recordings"
        try:
            folder.mkdir(exist_ok=True)
            os.startfile(folder)
        except OSError as error:
            messagebox.showerror("Videos", str(error), parent=self.root)

    def poll(self) -> None:
        error = None
        while True:
            try:
                event = self.events.get_nowait()
            except Empty:
                break
            if event is None:
                if self.closing:
                    self.root.destroy()
                    return
                self.worker = None
                self.stats = replace(self.stats, status="Idle")
                self.start_button.configure(state="normal")
                self.calibrate_button.configure(state="normal")
                self.record_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
            elif isinstance(event, Exception):
                error = event
            else:
                self.stats = event

        self.status.set("Stopping" if self.worker and self.stop.is_set() else self.stats.status)
        self.video_status.set(self.stats.recording or "Video only · Saved under recordings")
        for label in ("Score", "Lines", "Level"):
            value = getattr(self.stats, label.lower())
            self.values[label].set(f"{value:,}" if value is not None else "—")
        for label, count in zip(("Singles", "Doubles", "Triples", "Tetrises"), self.stats.clears):
            self.values[label].set(str(count))
        rate = self.stats.tetris_rate
        self.values["Tetris rate"].set("—" if rate is None else f"{rate:.0%}")
        if self.worker and self.started_at is not None:
            self.elapsed = int(time.monotonic() - self.started_at)
        minutes, seconds = divmod(self.elapsed, 60)
        confidence = "" if self.stats.confidence is None else f"     Vision {self.stats.confidence:.0%}"
        self.detail.set(f"Piece {self.stats.piece or '—'}     Next {self.stats.next_piece or '—'}"
                        f"     Time {minutes:02}:{seconds:02}{confidence}")
        if error is not None:
            messagebox.showerror("Autopilot stopped", str(error), parent=self.root)
        self.root.after(80, self.poll)


def main() -> None:
    app_dir = _app_dir()
    os.chdir(app_dir)
    root = tk.Tk()
    Dashboard(root, app_dir / "config.yaml")
    root.mainloop()
