# 기술 구성

- Python 3.11 이상 표준 라이브러리로 JSON 형식과 CLI를 구현한다. 설치에는 setuptools를 사용한다.
- [Airflow 실행 환경](airflow.md)은 Python 3.12, Airflow 3.4.1, 표준 연산자 패키지, Beautiful Soup과 Selenium을 사용한다. 선택형 OpenAI 호출에는 HTTPX, Pydantic, python-dotenv를 사용한다. 버전은 `scripts/airflow/requirements.txt`에 고정한다.
- 개발용 Compose에 API 서버, DAG 처리기, 스케줄러, 트리거 처리기, Celery 워커, PostgreSQL, Redis와 초기화 작업이 있다. MongoDB 8.0과 GridFS는 작업 상태와 파일을 저장한다. 간편 실행의 기본 저장소는 SQLite다.
- Figma 플러그인은 JavaScript와 HTML을 사용한다. 빌드 과정이 없다. Python MCP 서버가 stdio와 루프백 WebSocket을 연결한다.
- `scripts/verify`는 Python unittest와 Node.js 20 이상에서 형식과 Figma 모의 테스트를 실행한다. `--regression`은 MCP 도구 모의 검사와 Airflow 통합 검사를 추가한다. 실제 MongoDB는 `scripts/airflow/verify --mongo`로 확인한다.
