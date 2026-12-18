# yt-shorts-generator

대본에서 쇼츠용 이미지까지 이어지는 Python 모듈과 Figma 플러그인의 공개용 뼈대입니다. 두 모듈이 같은 JSON을 읽는지 확인할 수 있습니다. 실제 쇼츠나 이미지를 만들려면 각 단계의 구현이 필요합니다.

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

`scripts/verify --regression`으로 Python과 Node.js 20 이상의 기본 테스트 러너를 실행합니다. 테스트는 Figma API를 모의로 대체합니다. 플러그인을 직접 확인하는 방법은 [Figma 안내](src/figma/README.md)에 있습니다.

[목표](VISION.md) · [시스템 지도](docs/system-map.md) · [문서 목록](docs/document-map.md)
