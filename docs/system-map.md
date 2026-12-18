# 시스템 지도

```text
소재 → Generator.generate ─┐
기존 결과 → import_assets ──┴→ Shorts → JSON → Figma 검사 화면
                                             └→ 프레임 구성 → 이미지 출력
```

`Generator`와 `import_assets`는 연결 위치를 보여준다. 공개 예제는 `Shorts`에 해당하는 JSON부터 시작한다. Python의 `check`와 Figma의 검사 화면이 같은 파일을 독립적으로 검증한다.

`FigmaBridge`는 별도 MCP 연동을 위한 빈 인터페이스다. 검사 화면은 이 인터페이스나 네트워크를 사용하지 않는다. 실제 프레임 구성과 이미지 출력은 구현되어 있지 않다.
