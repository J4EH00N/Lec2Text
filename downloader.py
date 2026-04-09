from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse, unquote
import re

from utils import ProgressPrinter, ensure_directory, format_seconds, is_url, looks_like_video_url, sanitize_filename


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


@dataclass
class ResolvedVideo:
    video_url: str
    title: str
    source_kind: str


def fetch_html(url: str, timeout: int = 20) -> str:
    try:
        import requests
    except ImportError as exc:
        raise RuntimeError(
            "requests가 설치되어 있지 않습니다. `pip install -r requirements.txt`를 먼저 실행하세요."
        ) from exc

    response = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    response.raise_for_status()
    return response.text


def extract_video_src_from_html(html: str, base_url: Optional[str] = None) -> Optional[str]:
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError(
            "beautifulsoup4가 설치되어 있지 않습니다. `pip install -r requirements.txt`를 먼저 실행하세요."
        ) from exc

    soup = BeautifulSoup(html, "html.parser")

    candidate = _find_video_candidate_in_soup(soup, base_url)
    if candidate:
        return candidate

    for iframe in soup.find_all("iframe", src=True):
        iframe_src = _normalize_src(iframe.get("src", ""), base_url)
        if iframe_src and looks_like_video_url(iframe_src):
            return iframe_src

    script_match = _find_mp4_in_text(soup.get_text("\n"))
    if script_match:
        return _normalize_src(script_match, base_url)

    for script in soup.find_all("script"):
        script_text = script.string or script.get_text(" ", strip=False)
        script_match = _find_mp4_in_text(script_text)
        if script_match:
            return _normalize_src(script_match, base_url)

    return None


def extract_title_from_html(html: str, default: str = "lecture_video") -> str:
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError(
            "beautifulsoup4가 설치되어 있지 않습니다. `pip install -r requirements.txt`를 먼저 실행하세요."
        ) from exc

    soup = BeautifulSoup(html, "html.parser")
    if soup.title and soup.title.text.strip():
        return sanitize_filename(soup.title.text.strip(), default=default)
    return default


def resolve_video_input(user_input: str) -> ResolvedVideo:
    normalized = user_input.strip()

    if normalized.lower().startswith("<video") or "<source" in normalized.lower():
        video_url = extract_video_src_from_html(normalized)
        if not video_url:
            raise ValueError("HTML 안에서 video src를 찾지 못했습니다.")
        return ResolvedVideo(video_url=video_url, title="lecture_video", source_kind="html_snippet")

    input_path = Path(normalized)
    if input_path.exists() and input_path.is_file():
        html = _read_html_file(input_path)
        video_url = extract_video_src_from_html(html)
        if not video_url:
            raise ValueError("로컬 HTML 파일 안에서 video src를 찾지 못했습니다.")
        title = sanitize_filename(input_path.stem, default="lecture_video")
        return ResolvedVideo(video_url=video_url, title=title, source_kind="html_file")

    if is_url(normalized) and looks_like_video_url(normalized):
        title = sanitize_filename(Path(unquote(urlparse(normalized).path)).stem, default="lecture_video")
        return ResolvedVideo(video_url=normalized, title=title, source_kind="direct_video")

    if is_url(normalized):
        html = fetch_html(normalized)
        video_url = extract_video_src_from_html(html, base_url=normalized)
        if not video_url:
            raise ValueError("페이지 안에서 video src를 찾지 못했습니다.")
        title = extract_title_from_html(html)
        return ResolvedVideo(video_url=video_url, title=title, source_kind="page_url")

    raise ValueError("입력 형식을 해석하지 못했습니다. mp4 URL, 페이지 URL, HTML 문자열, html 파일 경로를 사용하세요.")


def download_video(video_url: str, output_dir: Path, filename_stem: str) -> Path:
    try:
        import requests
    except ImportError as exc:
        raise RuntimeError(
            "requests가 설치되어 있지 않습니다. `pip install -r requirements.txt`를 먼저 실행하세요."
        ) from exc

    ensure_directory(output_dir)
    target_path = output_dir / f"{sanitize_filename(filename_stem)}.mp4"
    progress = ProgressPrinter("다운로드 진행")

    with requests.get(video_url, headers=DEFAULT_HEADERS, stream=True, timeout=60) as response:
        response.raise_for_status()
        total_size = int(response.headers.get("Content-Length", "0"))
        downloaded_size = 0
        started_at = __import__("time").monotonic()

        with target_path.open("wb") as file_handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    file_handle.write(chunk)
                    downloaded_size += len(chunk)
                    if total_size > 0:
                        elapsed = max(__import__("time").monotonic() - started_at, 0.001)
                        speed = downloaded_size / elapsed
                        remaining = max(total_size - downloaded_size, 0)
                        eta = remaining / speed if speed > 0 else -1
                        percent = (downloaded_size / total_size) * 100
                        progress.print(
                            f"{percent:5.1f}% ({downloaded_size / 1024 / 1024:.1f}MB / "
                            f"{total_size / 1024 / 1024:.1f}MB, 예상 남은 시간 {format_seconds(eta)})"
                        )
                    else:
                        progress.print(f"{downloaded_size / 1024 / 1024:.1f}MB 다운로드됨")

    progress.print(f"완료 ({target_path.name})", force=True)

    return target_path


def _normalize_src(src: str, base_url: Optional[str]) -> str:
    return urljoin(base_url, src) if base_url else src


def _find_video_candidate_in_soup(soup, base_url: Optional[str]) -> Optional[str]:
    for video_tag in soup.find_all("video"):
        if video_tag.get("src"):
            return _normalize_src(video_tag["src"], base_url)

        for source_tag in video_tag.find_all("source"):
            if source_tag.get("src"):
                return _normalize_src(source_tag["src"], base_url)

    for source_tag in soup.find_all("source"):
        if source_tag.get("src"):
            return _normalize_src(source_tag["src"], base_url)

    for tag in soup.find_all(src=True):
        src = tag.get("src", "")
        if ".mp4" in src.lower():
            return _normalize_src(src, base_url)

    return None


def _find_mp4_in_text(text: str) -> Optional[str]:
    if not text:
        return None

    patterns = [
        r'https?://[^\s"\'<>]+?\.mp4(?:\?[^\s"\'<>]*)?',
        r'["\']([^"\']+?\.mp4(?:\?[^"\']*)?)["\']',
    ]

    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1) if match.lastindex else match.group(0)

    return None


def _read_html_file(path: Path) -> str:
    encodings = ["utf-8", "utf-8-sig", "cp949", "euc-kr", "latin-1"]
    for encoding in encodings:
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"HTML 파일 인코딩을 읽지 못했습니다: {path}")
