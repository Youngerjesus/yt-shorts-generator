# yt-shorts-generator

Airflow가 저장된 게시물 한 편을 읽어 세로 카드와 클립 목록을 만듭니다. 터미널에서 15단계의 진행 상황을 보고, 브라우저에서 수집과 전처리부터 최종 결과까지 확인할 수 있습니다. 기본 실행은 오프라인입니다. OpenAI로 제목 선별부터 대본과 장면 구성까지 실행할 수도 있습니다. 두 모드 모두 Figma MCP와 Docker 없이 동작합니다.

## 한 번에 실행하기

Python 3.12가 있는 환경에서 저장소 루트에서 실행하세요. 처음 실행하면 Airflow 전용 가상 환경을 만들고 의존성을 설치합니다. 최초 설치에는 인터넷 연결이 필요합니다.

```sh
scripts/airflow/run
```

OpenAI를 사용하려면 저장소 루트의 `.env`에 `OPENAI_API_KEY`를 설정하고 다음 명령을 실행하세요. `.env`가 없으면 같은 이름의 환경 변수를 읽습니다.

```sh
scripts/airflow/run --llm openai
```

`gpt-6.2-sol`의 추론 강도를 `high`로 설정합니다. **제목·본문과 단계별 중간 결과를 OpenAI에 전송하며 비용이 발생합니다.** 선별을 통과한 글 한 편에 총 10회 요청합니다. 모델이 원고를 바탕으로 대본을 쓰고 다듬은 뒤 장면과 자막을 나눕니다. 원고 파일은 그대로 유지됩니다. 두 모드 모두 카드는 로컬에서 SVG로 그리며 이미지 생성 API는 호출하지 않습니다. 터미널에 단계별 시작·완료, 처리 건수, 요청과 응답, 소요 시간이 바로 표시됩니다. 오류나 선별 탈락 시 해당 단계에서 중단합니다.

파일 인자를 생략하면 이 컴퓨터의 `.runtime/story.txt`를 먼저 읽습니다. 해당 파일이 없으면 [예제 게시물](examples/story.html)로 실행합니다. 오프라인에서는 카드 세 장이 나옵니다. 로컬 원고가 있어도 `scripts/airflow/run examples/story.html`로 예제를 실행할 수 있습니다. 실행이 끝나면 출력된 `index.html` 경로를 브라우저에서 열어 보세요.

| `.runtime/shorts/<실행별 폴더>/` | 내용 |
| --- | --- |
| `index.html` | 전체 카드 미리보기와 제작 과정 링크 |
| `process.html` | 수집 통계와 본문, 정리된 문장, 모델 판정과 후보별 결과 |
| `process.json` | 15단계별 처리 결과와 소요 시간, 모델 호출 내역 |
| `shorts.json` | 제목, 순서대로 정리한 클립과 자막, 이미지 이름 |
| `clip-001.svg` 등 | 1080 × 1920 벡터 이미지. JSON의 이미지 이름에 `.svg`를 붙이면 됩니다. |

### 내 원고 사용하기

UTF-8 텍스트의 첫 줄에 제목을 쓰고 둘째 줄부터 본문을 씁니다. 오프라인에서는 줄바꿈이나 문장 부호 뒤의 공백에서 장면이 나뉩니다. 긴 문장은 여러 카드에 걸쳐 표시됩니다.

```sh
mkdir -p .runtime
printf '산책 일기\n오늘은 해가 일찍 떴다.\n강가에 도착하니 물안개가 걷혔다.\n' > .runtime/walk.txt
scripts/airflow/run .runtime/walk.txt
```

매번 새 결과 폴더를 만듭니다. 원문과 중간 결과가 보고서에 포함되므로 원고와 결과물을 공개 저장소에 추가하지 마세요. 이 버전은 입력 글을 이용한 텍스트 카드까지 만듭니다. 동영상 인코딩이나 업로드는 수행하지 않습니다.

[Airflow 운영 안내](docs/airflow.md)에 간편 실행 DAG와 기존 운영용 DAG 네 개의 차이, 재시도, 복구, Docker Compose 사용법을 정리했습니다.

## JSON 형식만 확인하기

Python 3.11 이상에서 실행합니다. 형식 검사에는 외부 서비스나 API 키가 필요 없습니다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
yt-shorts check examples/shorts.json
```

`형식 확인 완료 · 클립 2개`가 출력됩니다. [예제](examples/shorts.json)는 직접 만든 가상 데이터입니다.

| 영역 | 공개 버전에서 확인할 수 있는 것 | 비워 둔 부분 |
| --- | --- | --- |
| [Airflow](dags/) | 간편 제작 DAG, 자동 선별·수동 입력 DAG와 처리 지점 관리 | 비공개 평가·제작 규칙 |
| [공통 수집기](src/yt_shorts/operations/crawlers.py) | 출처 등록, 페이지 탐색, 중복 방지, 세션 복구 | 특정 사이트와 수집 기준 |
| [Python](src/yt_shorts/README.md) | 단계별 입출력, OpenAI 간편 실행, JSON 검사 | 원본 제작 엔진과 기존 데이터 변환 |
| [Figma](src/figma/README.md) | 동일한 JSON을 검사하는 플러그인 화면 | MCP 연결, 프레임 기획과 배치, 이미지 출력 |

간편 제작은 `scripts/airflow/run`에서 실행합니다. `yt-shorts generate`와 `yt-shorts import`는 별도 제작 엔진을 연결하는 자리입니다. 둘 다 종료 코드 1로 중단합니다. `check`는 형식이 맞지 않으면 2로 끝납니다.

## 작업 파일

| 필드 | 형식 |
| --- | --- |
| `title` | 비어 있지 않은 제목 |
| `clips` | 한 개 이상의 클립을 담은 배열 |
| `clips[].subtitles` | 한 개 이상의 빈칸이 아닌 문자열을 담은 배열 |
| `clips[].image` | 영문, 숫자, `-`, `_`로 만든 이미지 이름 또는 `null` |

추가 필드는 허용하지 않습니다. 제목과 자막의 내용은 검사 대상에서 제외되므로 실제 작업 파일을 커밋하지 마세요. [공개 범위](docs/public-scope.md)를 먼저 확인하세요.

## 개발

`scripts/verify`로 Python과 Node.js 20 이상의 기본 검사를 실행합니다. `scripts/airflow/setup` 또는 첫 간편 실행으로 Airflow 환경을 설치한 다음 `scripts/verify --regression`으로 통합 검사를 포함한 전체 테스트를 실행합니다. 테스트는 Figma와 OpenAI 응답을 모의로 대체합니다. 개발용 스킬은 [agentic-starter 설치와 검사](docs/agentic.md)를 참고하세요. 플러그인을 직접 확인하는 방법은 [Figma 안내](src/figma/README.md)에 있습니다.

[목표](VISION.md) · [시스템 지도](docs/system-map.md) · [문서 목록](docs/document-map.md)
