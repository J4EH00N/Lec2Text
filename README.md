# Lec2Text

합법적으로 접근 가능한 본인 LMS 강의에 대해서만 사용하는 개인용 CLI 프로젝트입니다.

이 도구는 아래 순서로 동작합니다.

1. 입력값이 `mp4 URL`인지 확인
2. 아니면 HTML 페이지 또는 HTML 문자열에서 `video src` 추출
3. 영상을 `.mp4`로 저장
4. `ffmpeg`로 `.mp3` 추출
5. `faster-whisper`로 한국어 텍스트와 `.srt` 생성
6. 작업이 끝나면 기본값으로 `mp4`와 `txt`만 남기고 `mp3`, `srt`는 정리
7. 마지막에 사용자에게 최종 파일명을 입력받아 `mp4`, `txt` 이름을 함께 변경

현재 기본 설정은 `GPU(cuda) 우선`입니다.
GPU 사용이 실패하면 자동으로 CPU로 전환합니다.

현재 버전은 아래 입력을 지원합니다.

- 직접 `mp4` URL
- LMS 강의 페이지 URL
- 브라우저에서 저장한 `.html` 파일
- `<video ...>` 또는 `<source ...>`가 들어 있는 HTML 문자열

제외 범위:

- DRM 우회
- 인증 우회
- 권한 없는 다운로드
- 불법 수집 자동화

## 1. 프로젝트 폴더 구조

```text
LMS/
├─ main.py
├─ downloader.py
├─ extractor.py
├─ transcriber.py
├─ utils.py
├─ requirements.txt
├─ README.md
└─ PROJECT_OVERVIEW.md
```

## 2. 왜 이 구조로 만들었는가

- `main.py`: 전체 흐름을 한눈에 볼 수 있게 합니다.
- `downloader.py`: 입력 해석, HTML 파싱, 다운로드를 담당합니다.
- `extractor.py`: `ffmpeg` 호출만 담당합니다.
- `transcriber.py`: 음성 인식과 결과 파일 저장을 담당합니다.
- `utils.py`: 파일명 정리, 로그, 공통 함수들을 모아 둡니다.

초보자 입장에서는 "파일마다 역할이 분리된 구조"가 나중에 수정하기 가장 쉽습니다.

## 3. 준비물

### Python

Windows에서 Python 3.10 이상을 권장합니다.

설치 확인:

```powershell
python --version
```

### 가상환경 생성

프로젝트 폴더에서 실행:

```powershell
python -m venv .venv
```

가상환경 활성화:

```powershell
.venv\Scripts\Activate.ps1
```

### 패키지 설치

```powershell
pip install -r requirements.txt
```

## 4. ffmpeg 설치 방법

### 방법 1: winget 사용

```powershell
winget install Gyan.FFmpeg
```

설치 후 새 PowerShell을 열고 확인:

```powershell
ffmpeg -version
```

### 방법 2: 직접 설치

1. FFmpeg Windows 빌드를 다운로드합니다.
2. 압축을 풉니다.
3. `bin` 폴더 경로를 시스템 `PATH`에 추가합니다.
4. PowerShell을 다시 열고 `ffmpeg -version`으로 확인합니다.

## 5. 단계별 구현

## 1단계: mp4 링크를 입력하면 다운로드되는 최소 기능

### 왜 이렇게 구현하는가

가장 먼저 "진짜로 파일이 받아지는지"를 검증해야 합니다.
이 단계가 통과되면 이후 단계는 모두 그 위에 얹는 구조가 됩니다.

### 핵심 코드

`[downloader.py](/d:/SJH_Data/01_Personal/02_Univ/LMS/downloader.py)`의 `download_video()`:

```python
with requests.get(video_url, headers=DEFAULT_HEADERS, stream=True, timeout=60) as response:
    response.raise_for_status()
    with target_path.open("wb") as file_handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                file_handle.write(chunk)
```

이 방식은 큰 파일도 메모리에 한 번에 올리지 않고 안전하게 저장할 수 있습니다.

### 실행 방법

```powershell
python main.py "https://example.com/video.mp4"
```

### 테스트 방법

- 실제 접근 가능한 작은 mp4 링크로 실행합니다.
- `output\...\.mp4` 파일이 생성되는지 확인합니다.

## 2단계: HTML에서 video src 추출

### 왜 이렇게 구현하는가

LMS 페이지는 보통 아래 중 하나로 실제 영상 주소를 숨기고 있습니다.

- `<video src="...">`
- `<video><source src="..."></video>`
- `<iframe src="...">`
- `<script>` 안 문자열에 포함된 `.mp4`

그래서 현재 코드는 위 후보를 순서대로 넓게 검사합니다.

### 핵심 코드

`[downloader.py](/d:/SJH_Data/01_Personal/02_Univ/LMS/downloader.py)`의 `extract_video_src_from_html()`:

```python
video_tag = soup.find("video")
if video_tag and video_tag.get("src"):
    return _normalize_src(video_tag["src"], base_url)

source_tag = soup.find("source")
if source_tag and source_tag.get("src"):
    return _normalize_src(source_tag["src"], base_url)
```

추가로 현재 버전은 `iframe`, 일반 `src` 속성, 스크립트 문자열 내부의 `.mp4` 패턴도 찾습니다.

### 실행 방법

페이지 URL 입력:

```powershell
python main.py "https://lms.example.ac.kr/lecture/page"
```

로컬 html 파일 입력:

```powershell
python main.py ".\sample_page.html"
```

HTML 문자열 직접 입력:

```powershell
python main.py "<video src='https://example.com/path/video.mp4'></video>"
```

### 테스트 방법

- 샘플 HTML 파일을 만들어 `video src`가 제대로 추출되는지 확인합니다.
- `src`가 상대경로일 때도 절대경로로 잘 바뀌는지 확인합니다.
- 브라우저에서 저장한 HTML이 `cp949` 또는 `euc-kr` 인코딩이어도 읽히는지 확인합니다.

예시 HTML:

```html
<html>
  <body>
    <video class="vc-vplay-video1" src="https://example.com/path/video.mp4"></video>
  </body>
</html>
```

## 3단계: mp3 추출

### 왜 이렇게 구현하는가

영상 자체보다 음성 인식에는 오디오만 필요합니다.
`ffmpeg`는 가장 널리 쓰이고 안정적인 변환 도구이므로 MVP에 적합합니다.

### 핵심 코드

`[extractor.py](/d:/SJH_Data/01_Personal/02_Univ/LMS/extractor.py)`의 `extract_mp3()`:

```python
command = [
    "ffmpeg", "-y", "-i", str(video_path),
    "-vn", "-acodec", "libmp3lame",
    "-ar", "16000", "-ac", "1", str(mp3_path),
]
```

설명:

- `-vn`: 영상 스트림 제외
- `-ar 16000`: 음성 인식에 무난한 샘플링 레이트
- `-ac 1`: 모노 채널로 단순화

### 실행 방법

`main.py`에서 자동으로 수행됩니다.

```powershell
python main.py "https://example.com/video.mp4"
```

### 테스트 방법

- `.mp3`가 생성되는지 확인합니다.
- 재생 가능한지 확인합니다.
- `ffmpeg -version`이 정상 동작하는지 확인합니다.

## 4단계: txt 변환

### 왜 이렇게 구현하는가

처음 버전에서는 서버 호출 없이 로컬에서 끝나는 방식이 관리와 개인정보 측면에서 단순합니다.
`faster-whisper`는 CPU 환경에서도 비교적 실용적이고, SRT 생성도 쉽습니다.

### faster-whisper를 추천하는 이유

- 로컬 오프라인 실행 가능
- Whisper 계열이라 품질이 안정적
- GPU가 있으면 훨씬 빠르게 처리 가능
- CPU에서도 fallback 가능
- 한국어 전사 지원

### 핵심 코드

`[transcriber.py](/d:/SJH_Data/01_Personal/02_Univ/LMS/transcriber.py)`의 `transcribe_audio()`:

```python
model = WhisperModel(model_size, device="cuda", compute_type="float16")
segments, _info = model.transcribe(audio_path.as_posix(), language=language, vad_filter=True)
```

현재 구현은 `--device auto`를 기본값으로 사용합니다.

- 먼저 `cuda + float16`
- 안 되면 `cuda + int8_float16`
- 그래도 안 되면 `cpu + int8`

### 실행 방법

```powershell
python main.py "https://example.com/video.mp4" --model small
```

기본값은 결과 정리 후 `mp4`와 `txt`만 남깁니다.
`srt`까지 보관하고 싶다면 아래처럼 실행합니다.

```powershell
python main.py "https://example.com/video.mp4" --model small --keep-srt
```

GPU만 강제로 쓰고 싶다면:

```powershell
python main.py "https://example.com/video.mp4" --model small --device cuda
```

CPU로 강제하고 싶다면:

```powershell
python main.py "https://example.com/video.mp4" --model small --device cpu
```

작업이 끝나면 콘솔에서 최종 파일명을 한 번 더 입력할 수 있습니다.

예:

```text
최종 파일명으로 사용할 강의명 또는 주차명을 입력하세요 (엔터를 누르면 현재 이름 유지): 5주차_1강_미적분
```

### 테스트 방법

- 실행 후 `.txt`, `.srt` 파일이 생성되는지 확인합니다.
- 긴 무음 구간이 있는 음성도 전사가 되는지 확인합니다.
- 첫 실행은 모델 다운로드 때문에 오래 걸릴 수 있으니 바로 종료하지 말고 기다립니다.

## 5단계: 전체 통합

### 왜 이렇게 구현하는가

초보자는 기능이 흩어져 있으면 흐름을 이해하기 어렵습니다.
그래서 `main.py`가 전체 순서를 한 줄씩 보여 주도록 만들었습니다.
추가로 현재는 다운로드와 음성 인식 중 진행률과 예상 남은 시간을 가능한 범위에서 출력합니다.

### 핵심 코드

`[main.py](/d:/SJH_Data/01_Personal/02_Univ/LMS/main.py)`:

```python
log_step("링크 확인 중")
resolved = resolve_video_input(input_value)

log_step("영상 다운로드 중")
downloaded_path = download_video(resolved.video_url, video_dir, safe_name)

log_step("mp3 변환 중")
extract_mp3(downloaded_path, mp3_path)

log_step("음성 인식 중")
txt_path, srt_path = transcribe_audio(mp3_path, video_dir, model_size=args.model, language="ko")
```

### 실행 방법

```powershell
python main.py "https://example.com/video.mp4"
```

또는 입력 없이 실행:

```powershell
python main.py
```

그러면 프롬프트에서 입력을 받을 수 있습니다.

### 테스트 방법

- 직접 mp4 URL
- 페이지 URL
- 로컬 HTML 파일
- HTML 문자열

위 4가지를 각각 시험해 봅니다.

## 6단계: 예외 처리 및 개선

### 왜 이렇게 구현하는가

초보자가 가장 많이 막히는 지점은 "왜 실패했는지 모르는 상태"입니다.
그래서 단계별로 사람이 이해할 수 있는 오류 문구를 우선 넣었습니다.

### 현재 처리하는 대표 오류

- 잘못된 URL 또는 지원하지 않는 입력
- HTML 안에 `video src` 없음
- 다운로드 실패
- `ffmpeg` 미설치
- 음성 인식 결과 없음
- Whisper 모델 로드 실패

### 확인 포인트

- 에러가 났을 때 콘솔에 `[ERROR] ...` 형태로 보이는지 확인합니다.

## 6. 실행 예시

### 입력

```powershell
python main.py "https://example.com/path/video.mp4" --model small
```

### 콘솔 출력 예시

```text
[INFO] 링크 확인 중
[INFO] 입력 유형: direct_video
[INFO] 영상 주소: https://example.com/path/video.mp4
[INFO] 영상 다운로드 중
[INFO] 다운로드 진행:  35.2% (84.4MB / 239.5MB, 예상 남은 시간 1분 12초)
[INFO] mp3 변환 중
[INFO] 음성 인식 중
[INFO] Whisper 실행 장치: cuda (float16)
[INFO] 음성 인식 진행:  41.8% (처리 구간 18분 22초 / 43분 55초, 예상 남은 시간 6분 11초)
[INFO] 임시 mp3 삭제 완료: lecture_video.mp3
[INFO] 보조 srt 삭제 완료: lecture_video.srt
[INFO] 파일명 변경 완료: 5주차_1강_미적분
[INFO] txt 저장 완료: output\lecture_video\lecture_video.txt
[INFO] mp4 저장 완료: output\lecture_video\lecture_video.mp4
```

### 결과 파일 예시

```text
output/
└─ lecture_video/
   ├─ 5주차_1강_미적분.mp4
   ├─ 5주차_1강_미적분.txt
```

`--keep-srt` 옵션을 주면 `.srt`도 함께 남길 수 있습니다.

## 7. 바로 따라하는 빠른 시작

아래 순서만 그대로 따라 하면 됩니다.

1. PowerShell에서 프로젝트 폴더로 이동합니다.
2. 가상환경을 만듭니다.
3. 가상환경을 활성화합니다.
4. 패키지를 설치합니다.
5. `ffmpeg`를 설치합니다.
6. `python main.py "직접 mp4 링크"`로 먼저 테스트합니다.
7. 그 다음 LMS 페이지 URL 또는 HTML 파일로 확장합니다.

실행 명령 모음:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
winget install Gyan.FFmpeg
python main.py "https://example.com/video.mp4"
```

## 8. 초보자를 위한 주의사항

- LMS 페이지가 로그인 세션이 필요한 경우, 현재 코드는 브라우저 세션을 공유하지 않습니다.
- 즉, `requests`로 바로 접근 가능한 페이지에서만 HTML 추출이 됩니다.
- 인증이 필요한 페이지는 "브라우저에서 저장한 html 파일"을 입력하는 방식으로 먼저 테스트하는 것이 안전합니다.
- 저장한 HTML 파일은 `utf-8`, `utf-8-sig`, `cp949`, `euc-kr` 등을 순서대로 시도해서 읽습니다.
- 이 프로젝트는 접근 제한 우회 기능을 넣지 않습니다.
- 기본 설정에서는 작업 완료 후 중간 산출물 `mp3`와 보조 산출물 `srt`를 자동 삭제합니다.
- 작업 마지막에는 사용자가 입력한 강의명 또는 주차명으로 `mp4`, `txt` 파일명을 함께 바꿉니다.

## 9. Whisper 첫 실행 경고 설명

처음 `faster-whisper`를 실행하면 모델 파일을 한 번 다운로드합니다.
이때 아래 같은 문구가 나올 수 있는데, 대부분은 치명적인 에러가 아닙니다.

### `unauthenticated requests to the HF Hub`

- 의미: Hugging Face에서 로그인 없이 모델을 다운로드 중이라는 뜻입니다.
- 영향: 처음 다운로드 속도나 제한에 약간 영향이 있을 수 있습니다.
- 보통은 그냥 기다리면 됩니다.

### `cache-system uses symlinks by default ... your machine does not support them`

- 의미: Windows에서 심볼릭 링크를 못 써서 캐시를 비효율적으로 저장한다는 뜻입니다.
- 영향: 디스크를 조금 더 쓸 수 있지만 실행 자체는 가능합니다.
- 보통은 무시해도 됩니다.

### GPU 관련 추가 확인

GPU를 쓰려면 NVIDIA 드라이버와 CUDA 호환 환경이 필요합니다.
이 프로젝트는 기본적으로 GPU를 먼저 시도하고, 로딩 실패 시 CPU로 자동 전환합니다.
예를 들어 `cublas64_12.dll is not found or cannot be loaded` 같은 오류가 나면 CUDA 런타임 DLL 문제로 보고 CPU로 자동 재시도합니다.

실행 중 아래 같은 로그가 보이면 GPU 사용이 된 것입니다.

```text
[INFO] Whisper 실행 장치: cuda (float16)
```

GPU가 실패하고 CPU로 내려가면 아래와 비슷한 로그가 보일 수 있습니다.

```text
[INFO] GPU 실행 실패로 CPU로 재시도합니다: ...
[INFO] Whisper 실행 장치: cpu (int8)
```

### 진짜 에러인지 확인하는 기준

아래 메시지가 나오면 정상 종료입니다.

```text
[INFO] txt 저장 완료: ...
[INFO] srt 저장 완료: ...
```

반대로 `[ERROR] ...`가 나오면 그때가 실제 실패입니다.

## 10. 향후 확장 아이디어

- 여러 강의 URL 일괄 처리
- GUI 추가
- 강의 제목 기반 자동 파일명 개선
- 텍스트 정제
- 요약 기능
- 로그 파일 저장
- 쿠키를 직접 다루지 않는 범위에서 사용자 제공 세션 헤더 입력 기능
- 자막에 타임스탬프 옵션 강화

## 11. 한국어 인식 정확도와 속도 추천

처음에는 아래 조합을 권장합니다.

- RTX 3060 같은 GPU 사용: `small`
- 정확도를 조금 더 원하면: `medium`
- 속도가 더 중요하면: `base`

권장 시작값:

```powershell
python main.py "https://example.com/video.mp4" --model small
```

## 12. 다음 개선 포인트

현재 MVP는 "단순하고 이해하기 쉬운 구조"를 우선했습니다.
다음 버전에서는 아래를 붙이면 좋습니다.

- HTML 안의 여러 video/source 후보 중 선택
- 파일명에 날짜와 강의명 자동 포함
- CLI 옵션 세분화
- 실패 시 재시도 로직
