# 장면에서 파인튜닝 데이터 만들기

[합성 프로젝트의 목표](data-synthesis.md)는 장면을 한 프레임에서 보이는 자세와 물체의 관계로 풀어 쓰는 모델을 학습하는 것이다. 이 CLI는 [장면을 선별](scene-selection.md)한 뒤 묘사 후보를 만들고, 사람 또는 이미지 판정 모델이 그림을 확인해 채택한 문장으로 대화형 지도 학습(SFT) 파일을 만든다. 이미지 생성은 `SKIP`이다. 학습 파일을 업로드하거나 학습 작업을 시작하지 않는다.

## 가상 이야기 5개로 실행하기

[Python CLI 설치](../README.md#python-cli-사용하기) 후 저장소 루트에서 실행한다. 기존 Airflow 가상환경을 이용하려면 아래 명령의 `yt-shorts`를 `PYTHONPATH=src .runtime/airflow-env/bin/python -m yt_shorts.cli`로 바꾼다.

```sh
run=.runtime/synthesis/demo
yt-shorts synthesis prepare examples/scenes.json "$run"
```

[예제](../examples/scenes.json)에서 학습용 세 장면과 검증용 한 장면의 후보가 생긴다. 최종 평가용 한 장면은 생성에 쓰지 않는다. 기본 실행은 장면과 사람이 적어 둔 세부 묘사에 구도를 더한다. 입력에 없는 자세나 물체의 관계까지 추론하려면 아래의 선택형 모델 단계를 쓴다.

| 작업 폴더의 파일 | 확인할 내용 |
| --- | --- |
| `plan.json` | 정제한 장면, 원본 그룹, 데이터 분할과 생성 설정 |
| `candidates.jsonl` | 한 줄에 한 후보. `item.scene`이 입력, `prompt`가 검토할 문장, `id`가 검토할 때 쓸 값이다. 수정본의 `parent`는 이전 후보 ID다. |
| `reviews.jsonl` | 후보에 대한 이미지 판정과 수정 제안. 처음에는 비어 있다. |

### 모의 판정으로 재시도 확인하기

아래 예제는 별도 폴더에서 [가상 판정과 수정문](../examples/judgments.json)을 재생한다. API 키가 필요 없다. 파일은 기본 후보 한 개씩에 맞춰 만들었다. 그림 생성과 모델 추론은 수행하지 않는다.

```sh
trial=.runtime/synthesis/trial
yt-shorts synthesis prepare examples/scenes.json "$trial"
yt-shorts synthesis judge "$trial" --simulate examples/judgments.json
yt-shorts synthesis export "$trial" .runtime/synthesis/trial-output
```

첫 시도에서 정원사와 도예가가 통과한다. 강아지는 한 번 고친 뒤 통과하고, 두 친구는 세 차례 실패한다. 모의 결과에는 `preview-`가 붙으므로 `preview-train.jsonl` 2건, `preview-validation.jsonl` 1건을 확인할 수 있다. 모의 판정과 일반 판정은 한 작업에서 섞을 수 없다.

### 직접 그림을 보고 검토하기

후보와 해당 후보로 만든 그림을 대조한다. 예를 들어 원반을 문 강아지가 공중에 떠 있어야 하는데 땅에 서 있다면 수정 요청을 기록한다. 아래는 **가상 판정을 사용한 연습**이다. 기본 예제의 ID는 `candidates.jsonl`에서 확인할 수 있다. 실제 작업에서는 각 후보의 ID와 검토한 그림의 별칭을 사용한다.

```sh
yt-shorts synthesis review "$run" 421dfbf55ccccca5e11da32d accept --image-id sample-clay
yt-shorts synthesis review "$run" 0c05a5f8070596392979be17 accept --image-id sample-plant
yt-shorts synthesis review "$run" 77878b1730690913f3db5627 reject --image-id sample-train
yt-shorts synthesis review "$run" 25389cf82821efe728ad1c38 revise --image-id sample-disc \
  --feedback '발이 잔디에 닿아 있다.' \
  --replacement '잔디 높이에서 옆으로 본 강아지. 원반 끝을 물고 네 발과 잔디 사이에 빈 공간이 보인다.'
yt-shorts synthesis refine "$run"
```

- `accept`는 그림이 의도와 일치했다는 검토자의 판정이다. 수동 검토 명령은 이미지 내용을 확인하지 않는다. `--image-id`에는 영문자·숫자·밑줄·하이픈으로 만든 별칭을 쓴다. 한 작업에서 이미지 별칭 하나는 후보 한 건에만 연결한다.
- `reject`는 해당 후보를 제외한다. `revise`는 실패 원인을 `--feedback`으로 남긴다. 오프라인에서는 `--replacement`에 완성한 새 문장을 적는다.
- `refine`은 수정 요청마다 새 ID의 미검토 후보를 추가한다. 이번 그림도 확인한 뒤 새 ID로 다시 검토한다. 같은 후보에 판정을 두 번 등록할 수 없다.
- 여러 건을 한꺼번에 검토한다면 `reviews.jsonl`에 직접 한 줄씩 추가할 수 있다. 예를 들어 `{"id":"후보ID","decision":"accept","image_id":"drawing-01"}` 형식이다. `plan.json`과 `candidates.jsonl`은 편집하지 않는다.

### 학습 파일 내보내기

```sh
yt-shorts synthesis export "$run" .runtime/synthesis/dataset-01
```

위 예제에서 수정본을 아직 검토하지 않았다면 학습 1건, 검증 1건, 미검토 1건이다. 아래는 학습 파일의 한 줄이다.

```json
{"messages":[{"role":"user","content":"도예가가 물레 위에서 그릇을 빚는다."},{"role":"assistant","content":"세로 화면, 눈높이에서 본 중간 거리. 도예가가 물레 위에서 그릇을 빚는다. 젖은 흙을 양손으로 감싸고 두 엄지는 그릇 안쪽 가장자리에 닿아 있다."}]}
```

| 파일 | 사용처 |
| --- | --- |
| `train.jsonl`, `validation.jsonl` | 장면과 채택한 문장만 포함한다. 검증용 채택 사례가 없으면 검증 파일은 비어 있다. |
| `test.jsonl` | 최종 비교용 그룹과 장면만 포함한다. 학습이나 후보 수정에 사용하지 않는다. |
| `lineage.jsonl` | 학습·검증 파일의 행 번호를 후보, 이야기 그룹과 이미지 별칭에 연결한다. |
| `report.json` | 입력 수, 중복, 분할, 유형별 분포, 미검토·채택·탈락·수정 건수와 내보내기 제외 사유를 확인한다. |

학습용 채택 사례가 0건이면 내보내기를 중단한다. 추가 검토 후에는 새 출력 폴더를 지정한다. 가상 예제는 파일 형식과 선별 흐름을 확인하는 용도다. 실제 학습 전에는 표본 수, 유형 편중, 평가 자료 유출 여부와 대상 서비스의 요구 사항을 따로 확인한다.

## 내 자료로 후보 만들기

`prepare`의 첫 번째 인수로 아래 자료 중 하나를 지정한다. 원문과 중간 파일은 Git에서 제외되는 `.runtime/`에 보관하고 사용 권한과 개인정보를 먼저 확인한다.

- 장면 JSON 배열 또는 한 줄에 한 장면인 JSONL. 필수 필드는 `story_id`, `scene`이다. 같은 원본에서 나온 각색본과 클립에는 같은 `story_id`를 붙인다. `details`에는 묘사에 필요한 추가 정보, `category`에는 동작이나 유형, `embedding`에는 같은 모델에서 미리 계산한 장면 벡터를 넣을 수 있다.
- [쇼츠 JSON](../examples/shorts.json). 클립마다 자막을 공백으로 연결하고 이미지 필드는 사용하지 않는다.
- [가상 HTML](../examples/story.html) 또는 첫 줄이 제목인 TXT. 로컬 쇼츠 제작 절차로 클립을 나눈다. 긴 장면은 여러 자막 카드로 쪼개질 수 있으므로 한 프레임에 필요한 맥락이 빠지면 장면 JSON을 사용한다.

쇼츠 JSON·HTML·TXT 한 파일은 이야기 하나로 취급해 학습에만 배정한다. 여러 이야기에 걸쳐 중복을 검사하고 분할하려면 **전체 이야기를 하나의 장면 목록으로 준비**한다. 서로 다른 실행에서 나온 학습·평가 파일을 그대로 합치면 그룹 분리가 보장되지 않는다.

### 프롬프트를 쓰기 전에 장면 고르기

[가상 장면](../examples/scenes.json)처럼 `visual`에 한 순간인지(`single_frame`), 모순이 없는지(`consistent`), 주체·동작·위치(`subject`, `action`, `space`)와 눈으로 확인할 조건 목록(`checks`)을 넣는다. 모순이나 여러 시점이 섞인 장면, 관찰 조건이 없는 장면은 제외한다. `prepare --limit 100`은 유형과 난이도를 번갈아 가며 최종 평가용까지 최대 100개를 남긴다. 중복으로 빠진 자리는 다음 장면으로 채운다.

모든 입력에 `visual`이 없는 오프라인 작업은 이전 형식과 호환되도록 `unrated`로 취급한다. 이 경우 수동 검토만 가능하다. 평가된 자료와 미평가 자료를 섞으면 미평가 자료를 제외한다. 유료 프롬프트 생성·모델 판정·모델 재작성에는 평가를 마친 입력이 필요하다.

### 모델을 선택하는 경우

**아래 명령은 외부 전송과 비용이 발생한다.** `assess`로 미평가 장면에 관찰 조건을 붙이거나 직접 작성한 장면 목록으로 `prepare`부터 시작할 수 있다.

```sh
yt-shorts synthesis assess examples/shorts.json .runtime/synthesis/assessed.jsonl --llm openai
yt-shorts synthesis prepare .runtime/synthesis/assessed.jsonl .runtime/synthesis/production --llm openai
yt-shorts synthesis judge .runtime/synthesis/production --openai-images .runtime/synthesis/drawings --max-attempts 3
```

`prepare`와 `refine`은 기본값이 `--llm off`다. 기존 쇼츠의 텍스트 모델 설정과 `OPENAI_API_KEY` 환경 변수를 쓴다. `SHORTS_ENV_FILE`이 지정되면 그 파일에서 키를 읽는다. 모델 사용은 각 단계에서 명시적으로 선택한다.

- `assess`는 미평가 장면과 세부 묘사만 한 건씩 보내 관찰 조건을 작성한다. 최종 분할 전이므로 평가용으로 배정될 수 있는 장면도 이 단계에 포함된다. 외부 전송에서 제외할 자료라면 직접 표시한다. 완료한 행까지 저장하고 같은 입력으로 재실행하면 남은 행부터 이어 간다.
- `judge --openai-images`에는 직접 준비한 그림 폴더를 지정한다. `candidates.jsonl`의 후보 ID를 파일명으로 쓰고 `.png`, `.jpg`, `.jpeg`, `.webp` 중 하나를 붙인다. 선택한 폴더의 해당 이미지 원본 바이트와 장면·세부 정보·관찰 조건이 전송된다. 촬영 위치 등 이미지 메타데이터도 전송될 수 있다. 파일이 없으면 대기하며, 같은 그림을 파일명만 바꿔 재사용할 수 없다.
- 모델 판정이 실패하면 같은 명령에서 이전 문장과 실패 근거를 보내 새 후보를 생성한다. 새 ID에 맞는 그림을 준비하고 같은 명령을 다시 실행한다. 판정 뒤 재작성 중 오류가 났다면 이전 그림도 그대로 두고 재실행한다. 기본 한도는 최초 후보당 평가 3회, 재작성 2회다. 수동 `revise`는 `refine`에서만 처리한다.
- `prepare`는 장면, 관찰 조건, 세부 묘사와 구도를 보내 구도·자세·공간 관계를 한 컷의 문장으로 합성한다. `--variants 1`이 기본이며 2 또는 3으로 늘릴 수 있다. 초기 최대 요청 수는 평가용을 제외한 정제 장면 수 × 후보 수다.
- `refine`은 직접 작성한 대체 문장이 없는 수정 요청에만 이전 후보와 피드백을 추가해 한 번씩 요청한다. 이미지 파일과 별칭, 임베딩은 전송하지 않는다.
- 한 작업 폴더에서는 명령을 한 번에 하나씩 실행한다. 오류가 나면 동일한 입력과 옵션으로 다시 실행한다. 저장한 후보는 재요청하지 않는다. 응답을 저장하기 전에 중단된 호출은 재실행 시 다시 청구될 수 있다.

## 중복과 분할 규칙

1. 유니코드·대소문자·공백을 정규화해 같은 장면을 하나로 줄인다. 유형과 난이도별로 순서를 정하며 같은 묶음에서는 세부 묘사가 있는 항목을 우선한다. 같은 장면이 서로 다른 이야기에서 나왔다면 두 이야기 전체를 한 그룹으로 묶는다.
2. NeMo Curator의 절차를 참고해 문자 3개 단위로 MinHash 서명을 만들고 LSH로 후보를 찾는다. Jaccard 유사도가 0.85 이상이면 같은 그룹에 둔다. 벡터가 제공되면 코사인 유사도 0.95 이상인 쌍도 연결한다. 연결된 그룹은 함께 배정한다. 남긴 대표와 직접 유사하고 주체·동작·위치와 관찰 조건까지 같으면 프롬프트 작성 전에 제외한다. 두 임계값은 예제용 초기값이다.
3. 그룹 ID의 해시 순으로 검증과 최종 평가에 각각 약 10%씩 배정한다. 두 그룹부터 검증용 한 그룹, 세 그룹부터 평가용 한 그룹을 확보한다. 나머지는 학습용이다. 분할은 그룹 수 기준이며 입력 목록이 바뀌면 다시 계산한다.
4. 내보낼 때는 채택된 후보 중 한 장면에 하나만 남긴다. 검증용을 먼저 확보하고, 후보 번호가 작은 순서와 ID 순서로 검사한다. 이미 채택한 묘사와 동일하거나 어휘 중복이 높은 묘사를 제외한다.

이 구현은 로컬 CPU용이다. NeMo 패키지나 GPU 클러스터에 의존하지 않는다. LSH가 유사 쌍을 놓칠 수 있고, 선택형 벡터 비교는 모든 벡터 쌍을 계산하므로 대규모 자료에서는 비용이 커진다. 원본 그룹 ID를 우선 관리하고 `report.json`에서 빠진 유형과 제외 항목을 확인한다.
