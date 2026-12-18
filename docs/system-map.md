# 시스템 지도

## 간편 실행

`scripts/airflow/run` → `shorts_simple` → 로컬 글 수집 → 본문 정리와 선별 → 대본과 자막 배치 → 이미지 생성 SKIP → JSON과 미리보기 검사 → 실행별 폴더

[간편 제작 코드](../src/yt_shorts/operations/simple.py)는 공통 작업 함수를 재사용한다. `--llm openai` 선택 시 [모델 호출](../src/yt_shorts/operations/language.py)에서 선별, 분류, 평가와 제작을 처리한다. [진행 표시](../src/yt_shorts/operations/progress.py)는 터미널용 상태를 전달하고 [제작 보고서](../src/yt_shorts/operations/report.py)는 단계별 결과를 로컬에 남긴다. [미리보기 코드](../src/yt_shorts/operations/cards.py)는 클립별 자막을 HTML로 표시하고 출력 파일을 검사한다.

## 운영용 DAG 네 개

```text
수집 DAG → raw → 전처리 DAG → ready → 선별 후 제작 DAG ─┐
수동 입력 → manual → 수동 제작 DAG ──────────────────────┴→ assets
```

[운영 모듈](../src/yt_shorts/operations/)은 DAG 구성, 수집기, 작업 함수와 저장소로 나뉜다. 수집과 전처리는 DAG 트리거와 정기 스케줄로 연결된다. 제작은 수동 실행한다. [운영 안내](airflow.md)에 분기, 재시도와 복구 절차가 있다.

기본 실행에서 `assets`에는 모의 실행 기록만 들어간다. 실제 제작과 기존 출력 변환은 별도 구현 영역이다.

```text
Generator.generate 또는 import_assets → Shorts → JSON → Figma 검사 화면
```

공개 예제는 `Shorts`에 해당하는 JSON부터 시작한다. Python `check`와 Figma 검사 화면은 같은 파일을 독립적으로 검증한다. `FigmaBridge`는 MCP 연동을 위한 빈 인터페이스다. 실제 프레임 구성과 이미지 출력은 구현되어 있지 않다.
