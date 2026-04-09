from __future__ import annotations

import argparse
from pathlib import Path

from downloader import download_video, resolve_video_input
from extractor import extract_mp3
from transcriber import transcribe_audio
from utils import ensure_directory, log_error, log_step, sanitize_filename


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="LMS 강의 영상 다운로드 + mp3 추출 + 한국어 텍스트 변환 CLI"
    )
    parser.add_argument(
        "input_value",
        nargs="?",
        help="mp4 URL, 페이지 URL, HTML 문자열, 또는 로컬 html 파일 경로",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="결과물을 저장할 폴더 경로",
    )
    parser.add_argument(
        "--model",
        default="small",
        help="faster-whisper 모델 크기 (tiny, base, small, medium, large-v3 등)",
    )
    parser.add_argument(
        "--device",
        default="auto",
        choices=["auto", "cuda", "cpu"],
        help="음성 인식 장치 선택. 기본값 auto는 GPU(cuda) 우선, 실패 시 CPU로 전환합니다.",
    )
    parser.add_argument(
        "--keep-srt",
        action="store_true",
        help="기본값은 mp4와 txt만 남기고 srt/mp3는 삭제합니다. 이 옵션을 주면 srt를 보존합니다.",
    )
    return parser


def _cleanup_generated_files(mp3_path: Path, srt_path: Path, keep_srt: bool) -> None:
    if mp3_path.exists():
        mp3_path.unlink()
        log_step(f"임시 mp3 삭제 완료: {mp3_path.name}")

    if not keep_srt and srt_path.exists():
        srt_path.unlink()
        log_step(f"보조 srt 삭제 완료: {srt_path.name}")


def _rename_final_outputs(video_path: Path, txt_path: Path) -> tuple[Path, Path]:
    rename_input = input(
        "최종 파일명으로 사용할 강의명 또는 주차명을 입력하세요 "
        "(엔터를 누르면 현재 이름 유지): "
    ).strip()

    if not rename_input:
        log_step("파일명을 그대로 유지합니다.")
        return video_path, txt_path

    new_stem = sanitize_filename(rename_input, default=video_path.stem)
    new_video_path = video_path.with_name(f"{new_stem}{video_path.suffix}")
    new_txt_path = txt_path.with_name(f"{new_stem}{txt_path.suffix}")

    if new_video_path == video_path and new_txt_path == txt_path:
        log_step("입력한 이름이 현재 파일명과 같아서 변경하지 않습니다.")
        return video_path, txt_path

    if new_video_path.exists() or new_txt_path.exists():
        raise FileExistsError("같은 이름의 mp4 또는 txt 파일이 이미 존재합니다. 다른 이름을 입력해주세요.")

    video_path.rename(new_video_path)
    txt_path.rename(new_txt_path)
    log_step(f"파일명 변경 완료: {new_stem}")
    return new_video_path, new_txt_path


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    input_value = args.input_value or input("영상 URL 또는 HTML/파일 경로를 입력하세요: ").strip()
    output_dir = ensure_directory(Path(args.output_dir))

    try:
        log_step("링크 확인 중")
        resolved = resolve_video_input(input_value)

        safe_name = sanitize_filename(resolved.title, default="lecture_video")
        video_dir = ensure_directory(output_dir / safe_name)
        video_path = video_dir / f"{safe_name}.mp4"
        mp3_path = video_dir / f"{safe_name}.mp3"

        log_step(f"입력 유형: {resolved.source_kind}")
        log_step(f"영상 주소: {resolved.video_url}")

        log_step("영상 다운로드 중")
        downloaded_path = download_video(resolved.video_url, video_dir, safe_name)

        log_step("mp3 변환 중")
        extract_mp3(downloaded_path, mp3_path)

        log_step("음성 인식 중")
        txt_path, srt_path = transcribe_audio(
            mp3_path,
            video_dir,
            model_size=args.model,
            language="ko",
            device=args.device,
        )

        _cleanup_generated_files(mp3_path, srt_path, keep_srt=args.keep_srt)
        downloaded_path, txt_path = _rename_final_outputs(downloaded_path, txt_path)

        log_step(f"txt 저장 완료: {txt_path}")
        log_step(f"mp4 저장 완료: {downloaded_path}")
        if args.keep_srt:
            log_step(f"srt 저장 완료: {srt_path}")
        log_step(f"작업 폴더: {video_dir}")
        return 0

    except Exception as exc:
        log_error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
