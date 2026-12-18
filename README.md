# yt-shorts-generator

Airflow로 소재를 수집하고 전처리와 제작 작업을 관리하는 프로젝트입니다. 공개 버전에서 가상 게시물로 네 개의 DAG를 실행하고, Figma 플러그인이 Python과 동일한 JSON을 읽는지 확인할 수 있습니다. 콘텐츠 평가와 실제 이미지 제작은 별도 구현이 필요합니다.

## Airflow 실행

Python 3.12 환경에서 다음 명령으로 수집부터 모의 제작까지 검사합니다. 설치 후 검사에는 Docker, 외부 사이트나 모델 키가 필요 없습니다.

```sh
scripts/airflow/setup
scripts/airflow/verify
```

[Airflow 운영 안내](docs/airflow.md)에 DAG별 스케줄, 재시도, 작업 복구, Docker Compose 사용법을 정리했습니다.

## 예제 확인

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
| [Airflow](dags/) | 수집, 전처리, 자동 선별·수동 입력 DAG와 처리 지점 관리 | 실제 평가와 제작 작업 |
| [공통 수집기](src/yt_shorts/operations/crawlers.py) | 출처 등록, 페이지 탐색, 중복 방지, 세션 복구 | 특정 사이트와 수집 기준 |
| [Python](src/yt_shorts/README.md) | 단계별 입력과 반환 형식, JSON 검사 | 소재 처리, 대본·장면·클립·이미지 생성, 결과 조립과 변환 |
| [Figma](src/figma/README.md) | 동일한 JSON을 검사하는 플러그인 화면 | MCP 연결, 프레임 기획과 배치, 이미지 출력 |

`yt-shorts generate`와 `yt-shorts import`는 구현 위치를 보여주는 명령입니다. 둘 다 종료 코드 1로 중단합니다. `check`는 형식이 맞지 않으면 2로 끝납니다.

## 작업 파일

| 필드 | 형식 |
| --- | --- |
| `title` | 비어 있지 않은 제목 |
| `clips` | 한 개 이상의 클립을 담은 배열 |
| `clips[].subtitles` | 한 개 이상의 빈칸이 아닌 문자열을 담은 배열 |
| `clips[].image` | 영문, 숫자, `-`, `_`로 만든 이미지 이름 또는 `null` |

추가 필드는 허용하지 않습니다. 제목과 자막의 내용은 검사 대상에서 제외되므로 실제 작업 파일을 커밋하지 마세요. [공개 범위](docs/public-scope.md)를 먼저 확인하세요.

## 개발

`scripts/verify`로 Python과 Node.js 20 이상의 기본 검사를 실행합니다. Airflow 환경을 설치한 다음 `scripts/verify --regression`으로 통합 검사를 포함한 전체 테스트를 실행합니다. 테스트는 Figma API를 모의로 대체합니다. 플러그인을 직접 확인하는 방법은 [Figma 안내](src/figma/README.md)에 있습니다.

[목표](VISION.md) · [시스템 지도](docs/system-map.md) · [문서 목록](docs/document-map.md)
