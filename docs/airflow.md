# Airflow 운영 안내

## 간편 실행

`scripts/airflow/run`은 명시한 입력 파일, 로컬 전용 `.runtime/story.txt`, [저장소 예제](../examples/story.html) 순서로 한 편을 선택한다. 명시한 파일이 유효하지 않으면 실행을 중단한다. 파일 경로를 인자로 주면 UTF-8 텍스트나 예제와 같은 구조의 HTML을 읽는다. HTML에는 `article` 하나를 두고 그 안에 제목 링크와 `itemprop="articleBody"` 본문을 넣는다. 제목 링크는 예제처럼 상대 경로(`href="/walk"`)를 사용한다. 다른 출처의 링크는 수집 대상에서 제외한다. 수집기는 로컬 파일만 읽는다. 원래 게시판이나 DB에 접속하지 않는다.

`shorts_simple`은 15개 태스크를 한 DAG에 연결한다. 스케줄러나 Docker를 띄우지 않고 Airflow의 `dag.test()`로 실행한다. 수집과 전처리, 선별, 대본 정리, 장면 분할, JSON 조립과 저장에 기존 작업 함수와 처리 지점 관리 코드를 사용한다. 텍스트 입력은 자동으로 로컬 게시물 형식으로 감싼다. 한 번에 처리할 수 있는 글은 한 편이다.

### 수집부터 결과 확인까지

기본값 `--llm off`에서는 공백 정리, 문장 분리, 공지·광고 표지와 서술·대화 형식을 확인하고 문장 수, 중복, 종결 부호 등을 평가한다. `--llm openai`에서는 공개용으로 새로 작성한 짧은 지시문을 사용한다. OpenAI Responses API로 [`gpt-6.2-sol`](https://developers.openai.com/api/docs/models/gpt-6.2-sol)에 `reasoning.effort=high`, `store=false`와 단계별 JSON 스키마를 전달한다. 모델 출력은 다음 단계에 넘기기 전에 검증한다.

| 순서 | Airflow 태스크 | 처리 내용 | OpenAI 요청 수 |
| --- | --- | --- | --- |
| 01 | `run_crawler` | 제목·본문 추출, 불필요한 HTML 요소 제거, 이미지 수 집계, 주소 중복과 본문 길이 검사, 제목 선별 | 1 |
| 02 | `get_high_watermark` | 마지막으로 처리한 글의 위치 조회 | 0 |
| 03 | `fetch_new_raw_stories` | 새 글 한 건을 이번 배치로 확정 | 0 |
| 04 | `preprocess_stories` | 제목·본문 공백과 빈 줄 정리. 이미지 다운로드와 설명 생략 | 0 |
| 05 | `identify_stories` | 문장 분리. 모델 사용 시 이야기 여부와 유형 분류 | 1 |
| 06 | `assess_stories` | 제목과 본문 확인, 1~5점 적합도와 제작 여부 판정 | 1 |
| 07 | `finalize_stories` | 전처리 결과와 문장 수 저장 | 0 |
| 08 | `update_high_watermark` | 전처리를 마친 위치 갱신 | 0 |
| 09 | `filter_stories` | 평가를 통과하고 문장이 있는 글만 제작 대상으로 선택 | 0 |
| 10 | `create_scripts` | 모델로 대본 후보 5개를 한 번에 작성하고 한 개를 선택한 후 제목 작성 | 3 |
| 11 | `optimize_story` | 모델로 선택한 초안을 5가지로 다듬고 한 개 선택 | 2 |
| 12 | `create_scenes` | 장면과 클립별 자막 구성 | 2 |
| 13 | `create_images` | **이미지 생성 SKIP** · 이미지 API 호출과 파일 생성 생략 | 0 |
| 14 | `create_assets` | 클립 JSON과 자막 미리보기 조립 및 검사 | 0 |
| 15 | `update_watermark` | 제작 완료 위치 갱신, 클립 수 확인과 과정 보고서 작성 | 0 |

오프라인에서는 15단계 전체에서 모델을 호출하지 않는다. 10~12단계에서 기존 제목과 문장을 유지하고 공백과 자막 줄바꿈을 정리한다. OpenAI 모드로 끝까지 진행하면 총 10회 호출한다. 10단계와 11단계에서는 각각 후보 5개를 한 번에 생성하고 별도 요청으로 선택한다. `process.json`의 모델 응답에서 `drafts`는 작성 순서대로 담은 후보 배열이고 `choice`는 그중 선택한 번호다. 공백을 제외한 내용이 중복되거나 후보 수가 5개가 아니면 중단한다. 선택 번호는 1부터 5까지다. 실행 후 `process.json`의 `calls`에서 전체 호출 수를, `steps[].calls`에서 각 단계의 호출 내역을 확인할 수 있다.

선택한 글 한 편을 다시 처리하므로 최소 길이는 공백 제외 1자다. `--min-chars`로 기준을 올리면 제목 요청 전에 길이를 검사한다. 간편 실행은 매번 별도 작업 공간에서 시작하며 중복 검사와 처리 위치는 실행 안에서만 유지된다. 모델이 글을 제외하거나 요청이나 응답 검증이 실패하면 완료 결과를 만들지 않는다. 자동 재시도는 없으며 다시 실행하면 새 요청에 비용이 발생한다.

터미널에는 제목·본문·모델 응답 전문이 나오지 않는다. `process.html`에서 각 단계를 펼치면 추출한 글과 정리 후 본문, 문장별 결과, 판정 이유와 대본 후보를 볼 수 있다. `process.json`도 같은 내용을 포함한다. 보고서는 원문을 포함하므로 공유 전에 확인한다.

클립에는 자막을 세 줄까지 배치하고 `image`는 `null`로 저장한다. `create_images`는 Airflow에서 `skipped`로 기록한다. `create_assets`는 `none_failed` 규칙으로 장면 구성 결과를 읽어 미리보기를 만든다. 이미지 생성만 건너뛰고 나머지 14개 태스크가 성공했는지, 자막과 미리보기가 일치하는지 검사한다. 검사에 통과한 결과만 `.runtime/shorts/` 아래 실행별 폴더에 남긴다. 성공과 실패 모두 임시 Airflow DB와 실행 로그를 정리한다. 실패하면 입력 형식을 확인한 뒤 같은 명령으로 다시 실행한다.

`scripts/airflow/run`은 실행마다 별도 환경을 사용한다. 기존 네 DAG의 스케줄과 저장 설정에는 영향을 주지 않는다. Compose에서 `shorts_simple`을 직접 실행하면 예제 입력과 워커의 공유 `state` 볼륨을 사용한다. 결과는 그 볼륨의 `simple/<실행 해시>/output` 아래에 있다.

## MongoDB와 GridFS

기본 간편 실행은 임시 SQLite에 작업을 저장한다. `--mongo`를 선택하면 [MongoStore](../src/yt_shorts/operations/mongo.py)가 원문과 제작 대기열(`queue`), 단계별 결과(`results`), 고정된 배치(`batches`), 처리 위치(`cursors`)를 관리한다. 실행별 범위를 나누고 마지막 처리 위치와 대기열 저장을 한 트랜잭션으로 묶는다. 단일 노드 복제 세트를 사용한다.

간편 실행은 최종 HTML과 JSON 네 파일을 GridFS의 `artifacts` 버킷에 저장하고 다시 읽어 검증한다. 네 파일이 모두 확인되면 `exports`에 파일 ID와 SHA-256을 기록한다. 같은 실행에서 마지막 태스크를 다시 실행하면 저장된 보고서를 확인하고 복구한다. MongoDB 작업 트랜잭션과 GridFS 업로드는 별개다. 영속 DB에는 중간 결과도 남으므로 실제 원고를 넣기 전에 보관 범위를 확인한다.

### 임시 MongoDB로 검증

```sh
scripts/airflow/setup
scripts/airflow/with-mongo scripts/airflow/run examples/story.html --mongo
scripts/airflow/verify --mongo
```

`with-mongo`는 로컬 `mongod`를 임시 디렉터리에 시작하고 운영체제가 할당한 루프백 포트로만 연결한다. 캐시는 256 MiB, 복제 로그는 64 MiB다. 실행 전 디스크 여유 공간 3 GiB를 확인한다. 테스트용 DB는 인증 없이 로컬 프로세스에서 접근할 수 있으므로 가상 자료만 사용한다. 명령 종료 시 프로세스와 DB를 정리한다. `verify --mongo`는 같은 방식으로 실제 DAG 다섯 개, 중복 처리, 트랜잭션 복구와 GridFS 파일 읽기·쓰기를 검사한다.

### Compose로 DB만 유지

```sh
python3 scripts/airflow/init_env.py
docker compose --env-file .runtime/compose.env up -d --wait mongo
scripts/airflow/run examples/story.html --mongo
docker compose --env-file .runtime/compose.env stop mongo
```

실행기는 Compose의 루프백 포트와 로컬 설정 파일을 사용한다. 임시 실행기가 전달하는 주소 외에는 셸의 `SHORTS_MONGO_URI`를 해제한다. 영속 DB는 `documents` 볼륨을 쓴다. Docker를 켜면 기존 서비스도 시작될 수 있으므로 디스크와 메모리 여유를 확인한다.

## 회귀 검사

로컬 검사에는 Python 3.12가 필요하다. 저장소 루트에서 아래 두 명령을 실행하면 별도 가상 환경을 만들고 임시 메타데이터 DB에서 실제 Airflow DAG를 실행한다. 최초 설치에는 인터넷 연결이 필요하다.

```sh
scripts/airflow/setup
scripts/airflow/verify
```

설치 버전은 `scripts/airflow/requirements.txt`에 있다. 운영용 DAG 네 개의 기본 제공 `simulation`은 메모리에 있는 예제 HTML 두 페이지와 수동 입력 한 건만 사용한다. 외부 수집, 모델 호출과 이미지 제작은 하지 않는다. 테스트 종료 시 임시 DB와 로그를 지운다.

## 스케줄과 분기

| DAG | 실행 조건 | 처리 방식 |
| --- | --- | --- |
| `shorts_simple` | 수동 실행 | 로컬 글 한 편에서 자막 미리보기와 JSON을 만든다. |
| `raw_story_crawl_dag` | 1시간마다 | 페이지 수를 제한하고 새 글을 저장한다. 한 건 이상 추가했을 때만 전처리를 요청한다. |
| `story_preprocessing_pipeline` | 수집 직후 또는 6시간마다 | 지난 처리 지점 이후의 항목을 조회한다. 조회, 정리, 식별 단계에서 대상이 없으면 뒤 단계를 생략한다. |
| `shorts_asset_creator` | 수동 실행 | 전처리된 대기열에서 대상을 선별한 뒤 제작 단계를 실행한다. |
| `manual_shorts_asset_creator` | 수동 실행 | 별도 입력을 받아 같은 제작 단계를 실행한다. 자동 선별 대기열의 처리 지점은 바꾸지 않는다. |

DAG별 동시 실행은 하나이며 과거 실행을 한꺼번에 재생하지 않는다. 전처리 요청은 별도의 실행으로 등록한다. 수집 DAG가 성공해도 전처리 완료는 해당 DAG에서 따로 확인해야 한다. 전처리의 정기 실행은 수집 후 트리거를 놓친 경우에도 남은 항목을 읽는다.

### 운영값

| DAG | 기본 입력 | 재시도 | 태스크 제한 시간 |
| --- | --- | --- | --- |
| 간편 실행 | 글 1편 | 0회 | 1시간 |
| 수집 | `limit_page=10` | 1회 | 1시간 |
| 전처리 | `batch_size=100` | 0회 | 1시간 |
| 자동 선별 후 제작 | `batch_size=100` | 3회 | 기본 1시간, 이미지 2시간 |
| 수동 입력 후 제작 | `batch_size=50` | 2회 | 기본 1시간, 이미지 3시간 |

재시도 간격은 5분이다. 제작 DAG 두 개의 실행 제한 시간은 각각 6시간으로 설정했다. 실행 시 양의 정수로 배치 크기와 페이지 수를 지정할 수 있다. 예제의 새 레코드를 모두 처리하면 다음 실행에서는 중복을 만들지 않고 빈 분기로 간다.

## 장애 복구

- **페이지 수집 도중 실패** — 작업을 실패로 표시해 Airflow가 재시도한다. 이미 저장한 글은 출처와 주소로 중복을 검사한다. 같은 실행에서 앞서 저장한 건수도 집계하므로 재시도에서 새 글이 없어도 후속 처리가 이어진다.
- **일부 항목만 성공** — 같은 실행을 다시 시작해도 최초 배치 범위를 유지한다. 단계별로 완료된 항목을 읽고 누락된 항목부터 다시 처리한다. 외부 호출 직후 저장 전에 중단될 수 있으므로 별도 구현은 전달된 항목별 키를 중복 방지에 사용한다.
- **모두 제외** — 명시적으로 제외한 항목만 처리 완료로 기록한다. 선별에서 한 배치 전체가 제외돼도 다음 배치로 넘어간다. 생성 단계가 빈 값을 반환하면 실패로 처리한다.
- **저장 실패** — 결과 공개와 처리 지점 변경을 하나의 트랜잭션에 묶는다. 하나라도 저장할 수 없으면 둘 다 취소한다. 원인을 고친 뒤 Airflow에서 실패한 태스크와 그 이후 태스크를 다시 실행한다.
- **태스크 사이의 데이터** — 제작 원문은 작업 저장소에 둔다. 작업 함수가 XCom으로 반환하는 값은 건수와 진행 위치 등 요약뿐이다. 분기에 필요한 건수가 없거나 잘못되면 작업을 중단한다.

## 로컬 Docker Compose

[Airflow 공식 Docker 안내](https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html)를 참고해 단일 호스트의 개발용 구성을 마련했다. PostgreSQL은 Airflow 메타데이터와 Celery 실행 결과를 보관하고 Redis는 작업을 전달한다. 제작 데이터와 GridFS 파일은 MongoDB 8.0의 `documents` 볼륨에 저장한다. 간편 실행의 작업 파일은 `state` 볼륨에 둔다.

```sh
# 기존 인증값은 보존하고 누락된 값만 추가한다.
python3 scripts/airflow/init_env.py
docker compose --env-file .runtime/compose.env config -q
docker compose --env-file .runtime/compose.env up -d --build
docker compose --env-file .runtime/compose.env ps
```

1. `init`의 DB 마이그레이션이 끝나고 API와 스케줄러가 정상인지 확인한다. 웹 화면은 [로컬 Airflow](http://127.0.0.1:8080)에서 연다. 계정은 기본 Simple Auth Manager를 사용한다. 로컬에서만 API 컨테이너의 생성된 비밀번호 파일을 확인한다.
2. 초기 DAG는 일시 정지 상태다. 전처리를 먼저 활성화한 뒤 수집을 활성화한다. 전처리가 끝나면 두 제작 DAG를 각각 활성화하고 수동으로 실행한다.
3. 작업 그래프에서 `trigger_story_processing`, `update_high_watermark`, `create_assets`를 확인한다. 로그에서 `simulation=False`와 건수를 확인한다. MongoDB의 `queue`에서 `stream=assets`인 항목에 자막 결과가 저장된다. 두 제작 DAG도 이미지 생성은 건너뛴다.

```sh
docker compose --env-file .runtime/compose.env exec scheduler airflow dags list-import-errors
docker compose --env-file .runtime/compose.env down
```

`down`은 볼륨을 보존한다. `.runtime/compose.env`도 그대로 보관한다. 인증값을 포함할 수 있는 전체 Compose 출력과 컨테이너 로그는 공유하지 않는다.

## 외부 구현 경계

Compose는 `SHORTS_PROVIDER=local`로 예제 글과 실제 오프라인 제작 단계를 실행한다. 워커에서 `SHORTS_INPUT`과 `SHORTS_MANUAL_INPUT`으로 읽을 수 있는 파일을 지정할 수 있다. 자동 선별과 수동 입력은 별도 대기열을 사용한다. 모델 호출은 간편 실행에서만 명시적으로 선택한다. `shorts_simple`은 항상 독립적인 로컬 구현을 사용한다. 별도 환경에서는 각 워커에 동일한 패키지를 설치하고 `SHORTS_PROVIDER`에 모듈 이름을 지정한다. 해당 모듈의 `Provider`가 아래 메서드를 제공한다. DAG 실행 파라미터에서 모듈이나 수집 주소를 주입할 수 없다.

| 메서드 | 책임 |
| --- | --- |
| `sources()` | 허용한 출처와 로더를 등록한 `CrawlerDispatcher`를 컨텍스트 관리자로 제공한다. |
| `manual_items(run)` | 수동 입력의 고정 참조와 데이터 객체 쌍을 반환한다. |
| `process(stage, data, key)` | 각 단계의 결과 객체를 반환한다. 명시적 제외는 `FILTERS`에 속한 단계에서만 `None`으로 나타낸다. |

목록에 본문이 없으면 등록한 `load_article`로 개별 게시물을 읽는다. 이미 저장한 주소는 다시 요청하지 않는다. 일반 수집기는 `article`, `a[href]`, `itemprop="articleBody"`, `rel="next"`를 사용한다. 주소는 같은 출처로 제한하고 순환 링크를 끊는다. 실제 사이트별 추출 규칙, 브라우저 드라이버, 원본 평가와 생성 구현은 포함하지 않는다. 별도 브라우저를 연결할 때는 허용된 자료만 사용하고 네트워크와 리디렉션 정책을 로더에서도 적용한다.

SQLite는 `SHORTS_STATE_DIR` 아래에 모듈별로 DB를 분리하고 MongoDB는 `scope`로 구분한다. 상태 파일에는 원문이 들어갈 수 있다. 코드와 분리한 접근 제한 경로를 사용하고, 동작이 다른 구현끼리 같은 모듈 이름이나 상태 파일을 공유하지 않는다.
