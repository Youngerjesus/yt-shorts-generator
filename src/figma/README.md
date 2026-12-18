# Figma 플러그인

## 목적
Python 모듈과 같은 작업 파일을 Figma 안에서 확인한다.

## 책임
JSON을 검사하고 클립 개수를 표시한다. 프레임 구성, 생성과 내보내기 함수는 비어 있다.

## 위치
`src/figma/manifest.json`은 개발용 설정 예시다. `src/figma/ui.html`은 파일 선택 화면, `src/figma/code.js`는 검사와 출력 인터페이스를 담는다.

## 인터페이스
화면이 `check` 메시지를 보내면 플러그인은 `checked`와 클립 수 또는 `invalid`를 반환한다. `render`는 현재 `unavailable`로 응답한다.

## 관계
`examples/shorts.json`을 Python 모듈과 공유한다. 이 검사 화면은 MCP 서버나 외부 도메인을 사용하지 않는다. 자막과 이미지를 실제 화면에 배치하려면 [별도 Figma MCP 확장 안내](../../docs/figma-mcp.md)를 참고한다.

## 제약·불변조건
실제 플러그인 ID는 저장소에 두지 않는다. 형식 검사는 캔버스에 노드를 생성하지 않는다.

## 쓰는 때와 쓰면 안 되는 때
1. Figma 데스크톱의 개발 플러그인 메뉴에서 UI가 있는 새 플러그인을 저장소 밖에 만든다.
2. 새 플러그인의 ID를 유지하고 [매니페스트](https://developers.figma.com/docs/plugins/manifest/)의 나머지 설정을 `src/figma/manifest.json`과 맞춘다. 같은 폴더에 이 모듈의 `code.js`와 `ui.html`을 둔다.
3. 플러그인을 실행해 `examples/shorts.json`을 선택하고 **형식 확인**을 누른다. 클립 두 개가 표시되는지 확인한다.

실제 원고와 이미지가 담긴 파일은 사용하지 않는다.

## 기준(Source of Truth)
`src/yt_shorts/contract.py`에 맞춰 검사한다. 두 구현 사이의 호환성은 `tests/figma/contract.test.js`에서 확인한다.
