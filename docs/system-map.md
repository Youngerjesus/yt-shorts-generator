# 시스템 지도

## 처음 읽는 사람을 위한 제작 흐름

```mermaid
flowchart TD
    A[사용자가 준비한 TXT 또는 HTML 한 편] --> B[Airflow가 본문 정리와 선별 실행]
    B --> C{통과한 이야기의 제작 모드}
    C -->|오프라인| D[원문 문장 유지]
    C -->|OpenAI| E[초안 5개 중 1개 선택 → 수정안 5개 중 1개 선택]
    D --> F[장면과 클립 구성]
    E --> F
    F --> G[규칙 기반 한국어 줄바꿈]
    G --> H[사람이 대본과 자막 검수]
    H --> I[Figma MCP로 화면 배치]
    J[별도로 준비한 삽화] --> I
    I --> K[화면 검수 후 PNG 내보내기]
```

간편 실행은 자막 JSON과 미리보기를 저장하면 끝난다. 이후 검수와 Figma 연결은 작업자가 진행한다. [삽화용 학습 데이터 합성](data-synthesis.md)은 독립적인 실험으로 위 흐름에 포함되지 않는다.

## 간편 실행

`scripts/airflow/run` → `shorts_simple` → 로컬 글 수집 → 본문 정리와 선별 → 대본과 자막 배치 → 이미지 생성 SKIP → JSON과 미리보기 검사 → 실행별 폴더

[간편 제작 코드](../src/yt_shorts/operations/simple.py)는 공통 작업 함수를 재사용한다. `--llm openai` 선택 시 [모델 호출](../src/yt_shorts/operations/language.py)에서 선별, 분류, 평가와 제작을 처리한다. [진행 표시](../src/yt_shorts/operations/progress.py)는 터미널용 상태를 전달하고 [제작 보고서](../src/yt_shorts/operations/report.py)는 단계별 결과를 로컬에 남긴다. [미리보기 코드](../src/yt_shorts/operations/cards.py)는 클립별 자막을 HTML로 표시하고 출력 파일을 검사한다.

## 운영용 DAG 네 개

```text
수집 DAG → raw → 전처리 DAG → ready → 선별 후 제작 DAG ─┐
수동 입력 → manual → 수동 제작 DAG ──────────────────────┴→ assets
```

[운영 모듈](../src/yt_shorts/operations/)은 DAG 구성, 수집기, 작업 함수와 저장소로 나뉜다. 수집과 전처리는 DAG 트리거와 정기 스케줄로 연결된다. 제작은 수동 실행한다. [운영 안내](airflow.md)에 분기, 재시도와 복구 절차가 있다.

Compose의 `local`은 [텍스트 제작 코드](../src/yt_shorts/pipeline.py)와 [한국어 자막 분할](../src/yt_shorts/subtitles.py)을 사용해 MongoDB에 실제 자막 결과를 저장한다. `simulation`은 분기와 복구 검사용이다. 간편 실행은 선택에 따라 GridFS에 보고서를 보관한다.

## Figma로 넘기기

간편 실행의 `shorts.json`과 [가상 예제](../examples/shorts.json)는 같은 형식을 쓴다. Python `check`와 Figma 검사 화면은 이 형식을 각각 검증한다. `Generator.generate`는 파일 한 편을 자막으로 만들고 `import_assets`는 기존 클립을 공개 형식으로 변환한다. `FigmaBridge`는 MCP 요청을 개발 플러그인으로 전달한다.

이 저장소의 [Figma MCP 확장](figma-mcp.md)을 이용한 반자동 제작은 다음 순서로 진행한다.

```text
대본 → 장면 → 클립별 자막 ─┐
준비한 장면 이미지 ─────────┴→ 사람이 자막과 이미지 짝 확인
                            → MCP로 Figma 인스턴스에 배치
                            → 화면 검수 → PNG 내보내기
```
