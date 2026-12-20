# 에이전트 도구

[agentic-starter](https://github.com/Youngerjesus/agentic-starter/tree/8361fa472889189e7ab3c8d8011824347c984eea)의 버전을 `scripts/agentic/setup`에 고정했다. 쇼츠 실행에는 설치가 필요 없다.

## 프로젝트에 설치하기

Git, Python 3.12와 심볼릭 링크를 지원하는 환경에서 실행한다. `pytest`와 `PyYAML`은 도구 검사에 사용한다.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install "pytest>=8.4,<9" PyYAML
scripts/agentic/setup
scripts/verify --agentic
```

설치할 때마다 GitHub에서 지정한 커밋을 `.runtime/` 아래 임시 폴더로 내려받으므로 인터넷 연결이 필요하다. 이 폴더는 설치가 끝나면 자동으로 삭제된다. 설치 스크립트는 해당 커밋에서 추적 중인 호스트 설정, 스킬과 에이전트 정의, Agy 로그인 보호 도구, 개발 스크립트, 규칙과 라이선스를 프로젝트 경로에 복사한다. 차이가 있는 기존 파일을 발견하면 복사 전에 해당 경로를 알리고 중단한다. 설치 후 에이전트 세션을 다시 열어 설정을 읽게 한다. 별도 로그인이나 외부 모델 실행은 자동으로 진행하지 않는다.

- `.codex/`, `.claude/`, `.agents/`는 로컬 복사본이다. 공유할 버전은 설치 스크립트의 `REVISION`으로 관리한다.
- 루트의 제품 지침과 문서, `scripts/verify`, `.gitignore`는 이 프로젝트에서 관리한다. `.runtime/`, `.env`와 SQLite 파일은 항상 Git에서 제외한다. 템플릿의 실행 자료 추적 정책은 적용하지 않는다.
- `scripts/verify --agentic`은 스킬 링크, 제품 모듈 README, Neon과 Agy 연동부의 함수 호환성을 검사한다. 스타터 자체의 도구별 검사는 스타터 저장소의 [안내](https://github.com/Youngerjesus/agentic-starter#verification)를 따른다.
- 설계와 외부 교차 검토는 승인된 범위에서만 실행한다. 자문에는 필요한 공개 설계만 전달한다. 스타터의 개발용 모델 선택과 쇼츠 제작용 모델 설정은 별개다.
