# Python 모듈

## 목적
Airflow 작업을 실행하고 쇼츠 제작 단계와 데이터 전달 형식을 보여준다.

## 책임
수집, 작업 분기, 중복 제거, 배치 복구와 자막 미리보기 제작을 담당한다. 공개 JSON을 검사하고 제작 및 연동 단계의 입력과 반환 형식을 정의한다.

## 위치
`src/yt_shorts/operations/`에 Airflow 운영 코드를 둔다. 한국어 분할은 `src/yt_shorts/subtitles.py`에서 처리한다. 나머지는 `src/yt_shorts/contract.py`, `src/yt_shorts/pipeline.py`, `src/yt_shorts/figma.py`, `src/yt_shorts/cli.py`에 나눈다.

## 인터페이스
`scripts/airflow/run`은 `shorts_simple` DAG로 로컬 원고를 처리하고 단계별 보고서와 자막 미리보기를 만든다. `--llm openai`로 공개용 지시문을 사용하는 모델 단계를 켠다. DAG는 `src/yt_shorts/operations/airflow.py`를 통해 작업 함수 `execute`를 호출한다. 상세는 [운영 안내](../../docs/airflow.md)에 있다.

`read(path)`는 작업 파일을 `Shorts`로 읽고, `Shorts.to_json()`은 공개 형식을 검사한 뒤 문자열을 반환한다. `Generator.generate`와 `import_assets`는 각각 새 소재와 기존 결과를 받는 진입점이다.

`src/yt_shorts/synthesis/`는 장면별 후보와 검토 결과를 관리한다. [합성 CLI](../../docs/synthesis-cli.md)에서 채택된 장면과 묘사를 학습·검증용 JSONL로 내보낸다.

## 관계
`src/figma/code.js`와 같은 작업 파일을 읽는다. `FigmaBridge`는 선택한 컴포넌트에 자막과 준비된 그림을 배치하고 검수한 인스턴스를 PNG로 받는다.

## 제약·불변조건
이미지 생성은 생략한다. URL과 GridFS 참조는 공개 JSON에 기록하지 않는다. 원본의 임의 필드를 전달하지 않는다.

## 쓰는 때와 쓰면 안 되는 때
`yt-shorts check examples/shorts.json`으로 예제 형식을 확인한다. 실제 작업 파일을 익명화하는 용도로 사용하지 않는다.

## 기준(Source of Truth)
데이터 형식은 `src/yt_shorts/contract.py`, 공개 범위는 `docs/public-scope.md`를 따른다.
