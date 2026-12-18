# Figma MCP로 쇼츠 화면 만들기

이 저장소의 [Python MCP 서버](../src/yt_shorts/figma.py)와 [Figma 개발 플러그인](../src/figma/)을 함께 사용한다. Airflow는 Figma 없이 끝난다. 대본과 삽화를 검수한 뒤 별도로 연결해 템플릿에 배치하고 PNG를 내보낸다. 이전 확장의 Bun 서버나 중계기를 동시에 실행하지 않는다.

## 1. 자막과 작업 폴더 준비

저장소 루트에서 실행한다. 예제만 사용하면 이미지와 API 키가 필요 없다.

```sh
scripts/airflow/run examples/story.html
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[figma]'
command -v yt-shorts-figma
```

터미널에 표시된 `process.html`에서 10단계 대본, 11단계 수정본, 12단계 장면과 클립을 확인한다. OpenAI 모드는 장면별 내레이션을 작성하고 장면마다 클립을 나눈다. 각 장면에서 클립을 이어 붙였을 때 공백을 제외한 내용이 달라지면 중단한다. 오프라인 모드는 문장 단위로 장면을 만든다.

[한국어 자막 분할](../src/yt_shorts/subtitles.py)은 문장 경계, 쉼표, 어절, 인용구와 조사 위치를 고려해 줄바꿈을 고른다. 한 줄 최대 10자, 화면당 최대 세 줄이다. 하나의 내레이션이 여러 화면이 될 수 있다. `index.html`에서 줄바꿈을 확인한다. 실제 폰트 너비와 재생 시간은 별도로 확인한다.

## 2. 기존 그림 연결하기

**그림 생성은 항상 SKIP이다.** Kling AI나 Gemini 등에서 이미 준비한 그림이 있으면 아래 두 방법 중 하나를 사용한다. 자막만 배치할 때는 Airflow 결과의 `shorts.json` 그대로 진행한다.

- **Airflow 결과** — 같은 폴더에 로컬 전용 `images.json`을 만든다. `image`가 `null`이면 `clip-001`부터 클립 순서대로 연결한다. 연결하지 않은 클립은 그림 레이어가 숨겨진다. `image`가 이름인 경우에는 해당 이름의 매핑이 필수다.
- **기존 제작 결과** — `asset_output.json`을 직접 지정한다. 각 클립의 `images_urls`에서 첫 주소를 읽고 빈 배열이면 그림을 생략한다. `yt-shorts import`는 주소를 제외한 공개 JSON만 출력한다. 기존 그림을 함께 사용하려면 원래 작업 파일을 서버에 지정한다.

다음은 `images.json`의 가상 예시다. 실제 사용 시 직접 관리하는 주소나 GridFS 참조로 교체한다.

```json
{
  "clip-001": "https://example.invalid/rain.png",
  "clip-002": "gridfs://000000000000000000000001"
}
```

같은 장면에 사용할 그림을 반복 지정할 수도 있다. 기존 `asset_output.json`의 최소 예시는 다음과 같다.

```json
{
  "title": "산책",
  "clips": [
    {"subtitles": ["비가 그쳤다", "산책을 나갔다"], "images_urls": ["https://example.invalid/rain.png"]},
    {"subtitles": ["골목이 반짝였다"], "images_urls": []}
  ]
}
```

서버는 PNG와 JPEG를 그림당 8 MiB까지 읽는다. HTTPS는 `SHORTS_IMAGE_HOSTS`에 쉼표로 구분한 호스트만 허용한다. 리디렉션, 쿼리 문자열과 인증 정보가 든 URL은 허용하지 않는다. GridFS는 서버 환경의 `SHORTS_MONGO_URI`가 가리키는 DB의 `artifacts` 버킷을 쓴다. 임시 MongoDB는 명령 종료 시 사라지므로 재사용할 그림은 영속 저장소에 둔다.

## 3. 한 번 연결하고 배치하기

1. MCP 클라이언트에서 stdio 서버 명령을 앞에서 확인한 `yt-shorts-figma` 절대 경로로 설정한다. 인자는 없다. 서버 환경의 `SHORTS_WORK_DIR`은 **검수한 실행 폴더의 절대 경로**로 지정한다. 기본값은 서버 작업 디렉터리의 `.runtime`이다. 서버는 표준 입출력과 로컬 WebSocket 포트 `3055`를 사용한다.
2. [플러그인 설치 안내](../src/figma/README.md)에 따라 Figma 작업 복사본에 개발 플러그인을 준비한다. 세로형 메인 컴포넌트에 `subtitle_1`, `subtitle_2`, `subtitle_3` 텍스트 레이어를 만든다. 제목용 `title` 텍스트와 삽화용 `image_content` 사각형을 필요에 따라 추가한다. 같은 역할의 레이어 이름은 중복하지 않는다.
3. 메인 컴포넌트를 선택한다. MCP의 `join_channel`이 반환한 일회용 코드를 플러그인에 붙여 넣고 **연결 허용**을 누른다. `get_local_components`에서 선택한 템플릿의 `componentKey`를 확인한다. 이 값은 현재 파일의 컴포넌트 ID다.
4. MCP에서 `render_shorts`를 호출한다. 아래 예시에서 키와 시작 좌표를 작업 파일에 맞게 바꾼다. 기존 파일은 `filename`에 `asset_output.json`을 지정한다.

   ```json
   {"filename":"shorts.json","componentKey":"선택한 컴포넌트 ID","progressive":true,"x":0,"y":0}
   ```

   클립은 오른쪽으로, 자막이 누적되는 화면은 아래로 배치한다. 두 줄짜리 클립이면 첫 화면에 한 줄, 둘째 화면에 두 줄이 보인다. `progressive=false`면 클립당 한 화면을 만든다. 배치 도중 레이어가 없거나 폰트를 불러오지 못하면 이번 배치의 인스턴스를 제거한다. 연결이 끊어졌을 때는 재시도 전에 캔버스를 확인한다.
5. 반환된 순서대로 화면을 검수한다. `export_shorts`의 `node_ids`에 검수한 인스턴스 ID 배열을 전달한다. 작업 폴더의 `figma/<실행 ID>/0001.png`부터 차례로 저장한다. `archive=true`를 지정하면 같은 ID로 GridFS에도 보관한다. 내보내기까지 연결을 유지한다. 연결 종료 시 기존 인스턴스에 대한 편집 권한이 해제된다.

## 개별 도구

| 도구 | 인자와 역할 |
| --- | --- |
| `create_component_instance` | 선택한 `componentKey`, `x`, `y`, `name`으로 인스턴스 한 개 생성 |
| `scan_nodes_by_types` | 생성한 인스턴스의 `nodeId`와 `types` 배열로 하위 레이어 조회 |
| `set_text_content` | 자막 레이어 `nodeId`와 `text`로 글자 변경 |
| `set_image_from_url` | 그림 레이어 `nodeId`와 `imageUrl`로 준비된 삽화 적용 |
| `export_node_as_image` | 인스턴스 `nodeId`로 PNG 한 장을 MCP 클라이언트에 반환 |

연결과 편집은 작업자가 직접 선택한다. 민감한 원고, 주소, 채널 코드, 작업 파일이나 내보낸 PNG는 공개 저장소에 넣지 않는다. 자동 검사는 실제 Figma 문서에 접속하지 않고 모의 캔버스와 통신 상대를 사용한다.
