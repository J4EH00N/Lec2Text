from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse


def log_step(message: str) -> None:
    print(f"[INFO] {message}")


def log_error(message: str) -> None:
    print(f"[ERROR] {message}")


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def sanitize_filename(name: str, default: str = "lecture_video") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.rstrip(". ")
    return cleaned or default


def is_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def looks_like_video_url(value: str) -> bool:
    lowered = value.lower()
    return lowered.endswith(".mp4") or ".mp4?" in lowered


def write_text_file(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def format_timestamp(seconds: float) -> str:
    total_ms = int(seconds * 1000)
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, milliseconds = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}"


def format_seconds(seconds: float) -> str:
    if seconds < 0:
        return "알 수 없음"

    total_seconds = int(seconds)
    minutes, secs = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)

    if hours:
        return f"{hours}시간 {minutes}분 {secs}초"
    if minutes:
        return f"{minutes}분 {secs}초"
    return f"{secs}초"


class ProgressPrinter:
    def __init__(self, label: str, min_interval: float = 0.8) -> None:
        self.label = label
        self.min_interval = min_interval
        self._last_print = 0.0

    def print(self, message: str, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - self._last_print >= self.min_interval:
            print(f"[INFO] {self.label}: {message}")
            self._last_print = now
