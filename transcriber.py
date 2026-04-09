from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from extractor import get_media_duration
from utils import ProgressPrinter, format_seconds, format_timestamp, log_error, log_step, write_text_file


def transcribe_audio(
    audio_path: Path,
    output_dir: Path,
    model_size: str = "small",
    language: str = "ko",
    device: str = "auto",
) -> tuple[Path, Path]:
    try:
        _prepare_windows_gpu_dll_paths()
    except Exception:
        pass

    output_dir.mkdir(parents=True, exist_ok=True)
    txt_path = output_dir / f"{audio_path.stem}.txt"
    srt_path = output_dir / f"{audio_path.stem}.srt"

    if device == "auto":
        candidate_attempts = [
            ("cuda", "float16"),
            ("cuda", "int8_float16"),
            ("cuda", "int8"),
            ("cpu", "int8"),
        ]
    elif device == "cuda":
        candidate_attempts = [
            ("cuda", "float16"),
            ("cuda", "int8_float16"),
            ("cuda", "int8"),
        ]
    else:
        candidate_attempts = [("cpu", "int8")]

    last_returncode = None
    for attempt_device, attempt_compute_type in candidate_attempts:
        log_step(f"음성 인식 시도: {attempt_device} ({attempt_compute_type})")
        worker_result = _run_transcription_worker(
            audio_path=audio_path,
            output_dir=output_dir,
            model_size=model_size,
            language=language,
            device=attempt_device,
            compute_type=attempt_compute_type,
        )
        last_returncode = worker_result.returncode
        if worker_result.returncode == 0:
            return txt_path, srt_path

        if attempt_device == "cuda":
            log_step(
                f"GPU 워커가 비정상 종료되어 다른 GPU 설정으로 재시도합니다. "
                f"종료 코드: {worker_result.returncode}"
            )

    raise RuntimeError(f"음성 인식 워커가 비정상 종료되었습니다. 마지막 종료 코드: {last_returncode}")


def _transcribe_audio_in_process(
    audio_path: Path,
    output_dir: Path,
    model_size: str,
    language: str,
    requested_device: str,
    compute_type: Optional[str] = None,
) -> tuple[Path, Path]:
    try:
        _prepare_windows_gpu_dll_paths()
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper가 설치되어 있지 않습니다. `pip install -r requirements.txt`를 먼저 실행하세요."
        ) from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    progress = ProgressPrinter("음성 인식 진행", min_interval=1.0)

    segment_list, selected_device, selected_compute_type = _transcribe_with_fallback(
        WhisperModel=WhisperModel,
        audio_path=audio_path,
        model_size=model_size,
        language=language,
        requested_device=requested_device,
        progress=progress,
        requested_compute_type=compute_type,
    )
    log_step(f"Whisper 실행 장치: {selected_device} ({selected_compute_type})")

    if not segment_list:
        raise RuntimeError("음성 인식 결과가 비어 있습니다.")

    txt_lines = []
    srt_blocks = []

    for index, segment in enumerate(segment_list, start=1):
        text = segment.text.strip()
        if not text:
            continue

        txt_lines.append(text)
        srt_blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_timestamp(segment.start)} --> {format_timestamp(segment.end)}",
                    text,
                ]
            )
        )

    txt_path = write_text_file(output_dir / f"{audio_path.stem}.txt", "\n".join(txt_lines).strip() + "\n")
    srt_path = write_text_file(output_dir / f"{audio_path.stem}.srt", "\n\n".join(srt_blocks).strip() + "\n")
    progress.print("완료", force=True)
    return txt_path, srt_path


def _transcribe_with_fallback(
    WhisperModel,
    audio_path: Path,
    model_size: str,
    language: str,
    requested_device: str,
    progress: ProgressPrinter,
    requested_compute_type: Optional[str] = None,
):
    candidates = _build_device_candidates(requested_device, requested_compute_type)
    last_error: Optional[Exception] = None

    for device_name, compute_type in candidates:
        try:
            model = WhisperModel(model_size, device=device_name, compute_type=compute_type)
            segment_list = _run_transcription(model, audio_path, language, progress)
            return segment_list, device_name, compute_type
        except Exception as exc:
            last_error = exc
            if device_name == "cuda" and _is_cuda_runtime_error(exc):
                log_step(f"GPU 실행 실패로 CPU로 재시도합니다: {exc}")
                continue
            if device_name == "cuda" and requested_device.lower().strip() == "auto":
                log_step(f"GPU 초기화 또는 실행 실패, 다음 방식으로 재시도합니다: {exc}")
                continue
            if device_name == "cpu":
                break

    raise RuntimeError(f"Whisper 모델 로드 또는 전사 실패: {last_error}") from last_error


def _build_device_candidates(requested_device: str, requested_compute_type: Optional[str] = None) -> list[tuple[str, str]]:
    normalized = requested_device.lower().strip()

    if requested_compute_type:
        return [(normalized, requested_compute_type)]

    if normalized == "cuda":
        return [
            ("cuda", "float16"),
            ("cuda", "int8_float16"),
            ("cuda", "int8"),
        ]

    if normalized == "cpu":
        return [("cpu", "int8")]

    return [
        ("cuda", "float16"),
        ("cuda", "int8_float16"),
        ("cuda", "int8"),
        ("cpu", "int8"),
    ]


def _run_transcription(model, audio_path: Path, language: str, progress: ProgressPrinter):
    segments, _info = model.transcribe(audio_path.as_posix(), language=language, vad_filter=True)
    total_duration = get_media_duration(audio_path)

    segment_list = []
    started_at = __import__("time").monotonic()
    for segment in segments:
        segment_list.append(segment)
        if total_duration and total_duration > 0:
            percent = min((segment.end / total_duration) * 100, 100.0)
            elapsed = max(__import__("time").monotonic() - started_at, 0.001)
            speed_ratio = segment.end / elapsed if elapsed > 0 else 0
            remaining = (total_duration - segment.end) / speed_ratio if speed_ratio > 0 else -1
            progress.print(
                f"{percent:5.1f}% (처리 구간 {format_seconds(segment.end)} / "
                f"{format_seconds(total_duration)}, 예상 남은 시간 {format_seconds(remaining)})"
            )
        else:
            progress.print(f"처리 구간 {format_seconds(segment.end)}")

    return segment_list


def _is_cuda_runtime_error(exc: Exception) -> bool:
    message = str(exc).lower()
    cuda_keywords = [
        "cublas",
        "cudnn",
        "cuda",
        "curand",
        "cufft",
        "cudart",
        "dll",
    ]
    return any(keyword in message for keyword in cuda_keywords)


def _prepare_windows_gpu_dll_paths() -> None:
    if os.name != "nt":
        return

    candidate_dirs = [
        Path(sys_path)
        for sys_path in [
            r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin",
            Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages" / "nvidia" / "cublas" / "bin",
            Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages" / "nvidia" / "cudnn" / "bin",
            Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages" / "nvidia" / "cuda_nvrtc" / "bin",
        ]
    ]

    added_dirs = []
    for directory in candidate_dirs:
        if directory.exists():
            try:
                os.add_dll_directory(str(directory))
                added_dirs.append(str(directory))
            except (AttributeError, FileNotFoundError):
                pass

    if added_dirs:
        existing_path = os.environ.get("PATH", "")
        for directory in reversed(added_dirs):
            if directory not in existing_path:
                existing_path = f"{directory};{existing_path}"
        os.environ["PATH"] = existing_path


def _run_transcription_worker(
    audio_path: Path,
    output_dir: Path,
    model_size: str,
    language: str,
    device: str,
    compute_type: str,
):
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--audio-path",
        str(audio_path),
        "--output-dir",
        str(output_dir),
        "--model",
        model_size,
        "--language",
        language,
        "--device",
        device,
        "--compute-type",
        compute_type,
    ]
    return subprocess.run(command, check=False)


def _build_worker_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--audio-path", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--language", required=True)
    parser.add_argument("--device", required=True, choices=["cuda", "cpu"])
    parser.add_argument("--compute-type", required=True)
    return parser


def _worker_main() -> int:
    parser = _build_worker_parser()
    args = parser.parse_args()

    try:
        _transcribe_audio_in_process(
            audio_path=Path(args.audio_path),
            output_dir=Path(args.output_dir),
            model_size=args.model,
            language=args.language,
            requested_device=args.device,
            compute_type=args.compute_type,
        )
        return 0
    except Exception as exc:
        log_error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(_worker_main())
