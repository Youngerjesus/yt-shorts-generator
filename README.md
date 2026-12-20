# yt-shorts-generator

Airflow가 저장된 게시물 한 편을 읽어 자막과 클립 목록을 만듭니다. 터미널에서 15단계의 진행 상황을 보고, 브라우저에서 수집과 전처리부터 최종 결과까지 확인할 수 있습니다. 기본 실행은 오프라인입니다. OpenAI로 제목 선별부터 대본과 장면 구성까지 실행할 수도 있습니다. 두 모드 모두 Figma MCP와 Docker 없이 동작합니다. 별도로 제공하는 Figma MCP 서버와 플러그인으로 준비된 그림과 자막을 배치하고 검수한 화면을 PNG로 내보낼 수 있습니다.

## 예제로 실행하기

Python 3.12가 설치된 환경에서 저장소 루트로 이동해 아래 명령을 실행하세요. 처음에는 Airflow 전용 가상 환경을 만들고 의존성을 설치하므로 인터넷 연결이 필요합니다.

```sh
scripts/airflow/run examples/story.html
```

[예제 게시물](examples/story.html) 한 편을 로컬에서 읽습니다. 게시판이나 기존 DB에 접속하지 않습니다. 기본값인 `--llm off`에서는 API 키 없이 원문을 문장으로 나눠 자막을 만듭니다. 예제 실행이 끝나면 다음 요약과 결과 파일 네 개의 경로가 표시됩니다.

```text
완료 · 성공 14개 · 이미지 생성 SKIP 1개 · 클립 3개
```

`index.html`을 브라우저에서 열어 자막을 확인하세요. **제작 과정**에서 01단계의 수집 결과와 04단계의 정리된 본문을 비교할 수 있습니다.

| `.runtime/shorts/<실행별 폴더>/` | 내용 |
| --- | --- |
| `index.html` | 클립별 자막 미리보기와 제작 과정 링크 |
| `process.html` | 수집 통계와 본문, 정리된 문장, 모델 판정과 후보별 결과 |
| `process.json` | 15단계별 처리 결과와 소요 시간, 모델 호출 내역 |
| `shorts.json` | 제목과 클립별 자막. 모든 `image` 필드는 `null` |

### 내 원고 사용하기

파일 경로 없이 `scripts/airflow/run`을 실행하면 `.runtime/story.txt`를 우선 사용합니다. 이 파일이 없으면 예제 게시물을 읽습니다. 다른 원고를 사용하려면 아래처럼 파일 경로를 지정하세요.

UTF-8 텍스트의 첫 줄에 제목을 쓰고 둘째 줄부터 본문을 씁니다. 오프라인에서는 줄바꿈이나 문장 부호 뒤의 공백에서 장면이 나뉩니다. 긴 문장은 여러 클립에 걸쳐 표시됩니다.

```sh
mkdir -p .runtime
printf '산책 일기\n오늘은 해가 일찍 떴다.\n강가에 도착하니 물안개가 걷혔다.\n' > .runtime/walk.txt
scripts/airflow/run .runtime/walk.txt
```

매번 새 결과 폴더를 만듭니다. 원문과 중간 결과가 보고서에 포함되므로 원고와 결과물을 공개 저장소에 추가하지 마세요. 동영상 인코딩이나 업로드는 수행하지 않습니다.

### OpenAI로 대본 다시 쓰기

**제목·본문과 단계별 중간 결과가 OpenAI에 전송되며 비용이 발생합니다.** 저장소 루트의 `.env`에 `OPENAI_API_KEY`를 설정하세요. `.env`가 없으면 같은 이름의 환경 변수를 읽습니다. 전송할 파일을 명시하면 로컬 기본 원고를 실수로 보내는 일을 피할 수 있습니다.

```sh
scripts/airflow/run examples/story.html --llm openai
```

`gpt-6.2-sol`을 추론 강도 `high`로 사용합니다. 선별을 통과해 제작을 마친 글 한 편당 총 10회 요청합니다. 원고 파일은 그대로 두고 모델이 새 제목과 내레이션을 작성하고 다듬은 뒤 장면과 자막을 나눕니다. `process.html`의 10~12단계에서 대본 후보, 선택 이유와 최종 자막을 확인하세요.

두 모드 모두 13단계에 `[13/15] SKIP  이미지 생성 (create_images)`을 표시합니다. 이미지 API를 호출하거나 이미지 파일을 만들지 않습니다. 터미널에는 단계별 진행 상태와 처리 건수, 모델 요청·응답 여부와 소요 시간이 표시됩니다. 오류나 선별 탈락으로 중단되면 완료 결과를 저장하지 않습니다.

[Airflow 운영 안내](docs/airflow.md)에서 15단계별 처리 내용과 모델 호출 횟수, 운영용 DAG 네 개의 재시도와 복구, Docker Compose 사용법을 확인할 수 있습니다.

## 대본에서 Figma 화면까지

간편 실행은 12단계에서 대본을 클립별 자막으로 나눕니다. 오프라인에서는 원문의 문장을 사용하고, OpenAI 모드에서는 다듬은 대본을 장면과 클립으로 나눕니다. 두 모드 모두 한 화면에 최대 세 줄을 배치합니다. `process.html`에서 대본과 자막을 비교하고 `index.html`에서 클립별 줄바꿈을 확인하세요.

반자동 제작에서는 사람이 자막과 그림을 검토한 뒤 이 저장소의 MCP 서버와 Figma 플러그인으로 템플릿에 배치합니다. Kling AI나 Gemini 등으로 준비한 그림을 URL이나 GridFS로 연결할 수 있습니다. [Figma MCP로 쇼츠 화면 만들기](docs/figma-mcp.md)에 이미지 연결 방법과 인스턴스 생성부터 PNG 내보내기까지의 절차를 정리했습니다.

## Docker 없이 MongoDB와 GridFS로 실행하기

Python 3.12와 로컬 `mongod`가 필요합니다. `mongod`가 PATH에 없으면 `MONGOD` 환경 변수에 실행 파일의 절대 경로를 지정하세요.

```sh
scripts/airflow/setup
scripts/airflow/with-mongo scripts/airflow/run examples/story.html --mongo
scripts/airflow/verify --mongo
```

검증용 DB는 명령이 끝나면 자동 삭제됩니다. HTML과 JSON은 실행 폴더에 남습니다. 저장 자료를 유지하려면 [Compose와 MongoDB 운영 안내](docs/airflow.md)를 참고하세요.

## Python CLI 사용하기

Python 3.11 이상에서 실행합니다. 형식 검사에는 외부 서비스나 API 키가 필요 없습니다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
yt-shorts check examples/shorts.json
```

`형식 확인 완료 · 클립 2개`가 출력됩니다. [예제](examples/shorts.json)는 직접 만든 가상 데이터입니다.

설치한 CLI로 다음 작업도 할 수 있습니다.

```sh
mkdir -p .runtime/cli
yt-shorts generate examples/story.html > .runtime/cli/shorts.json
yt-shorts check .runtime/cli/shorts.json
```

`generate`는 로컬 텍스트 제작 단계를 실행하고 이미지 생략 안내를 표준 오류에 표시합니다. 단계별 보고서와 모델 호출은 Airflow 명령에서 지원합니다. `yt-shorts import 경로/asset_output.json`은 기존 자막과 이미지 참조를 공개 형식으로 변환합니다. 실제 이미지 주소는 출력하지 않습니다.

## 파인튜닝 데이터 합성

```sh
yt-shorts synthesis prepare examples/scenes.json .runtime/synthesis/demo
```

[가상 장면](examples/scenes.json)을 [품질·복잡성·다양성에 따라 선별](docs/scene-selection.md)하고 중복 검사 뒤 묘사 후보를 만듭니다. `synthesis judge`로 가상 판정을 재생하거나 준비한 그림을 평가해 실패한 후보를 다시 작성할 수 있습니다. [합성 CLI 안내](docs/synthesis-cli.md)에서 그림을 보고 판정을 기록하는 방법, 피드백을 반영해 후보를 고치는 방법과 채택한 예시를 학습·검증용 JSONL로 저장하는 방법을 확인하세요. 기본 실행은 오프라인이며 이미지 생성은 `SKIP`입니다.

## 작업 파일

| 필드 | 형식 |
| --- | --- |
| `title` | 비어 있지 않은 제목 |
| `clips` | 한 개 이상의 클립을 담은 배열 |
| `clips[].subtitles` | 한 개 이상의 빈칸이 아닌 문자열을 담은 배열 |
| `clips[].image` | 영문, 숫자, `-`, `_`로 만든 이미지 이름 또는 `null` |

추가 필드는 허용하지 않습니다. 제목과 자막의 내용은 검사 대상에서 제외되므로 실제 작업 파일을 커밋하지 마세요. [공개 범위](docs/public-scope.md)를 먼저 확인하세요.

## 개발

`scripts/verify`로 Python과 Node.js 20 이상의 기본 검사를 실행합니다. `scripts/airflow/setup` 또는 첫 간편 실행으로 Airflow 환경을 설치한 다음 `scripts/verify --regression`으로 통합 검사를 포함한 전체 테스트를 실행합니다. 검사에는 기본 Python 환경에도 위 CLI 의존성이 필요합니다. 자동 검사는 Figma와 OpenAI 응답을 모의로 대체합니다. 실제 MongoDB 검사는 별도 명령입니다. 개발용 스킬은 [agentic-starter 설치와 검사](docs/agentic.md)를 참고하세요. 플러그인을 직접 확인하는 방법은 [Figma 안내](src/figma/README.md)에 있습니다.

[목표](VISION.md) · [시스템 지도](docs/system-map.md) · [문서 목록](docs/document-map.md)
