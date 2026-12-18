"""Write only safe, live progress to the launcher. No input or model responses."""

import os
from pathlib import Path

LABELS = {
    "run_crawler": "글 수집과 1차 선별",
    "get_high_watermark": "마지막 처리 위치 조회",
    "fetch_new_raw_stories": "새 글 배치 확정",
    "preprocess_stories": "본문 정리와 이미지 확인",
    "identify_stories": "이야기 여부와 유형 분류",
    "assess_stories": "쇼츠 적합성 평가",
    "finalize_stories": "전처리 결과 저장",
    "update_high_watermark": "전처리 위치 갱신",
    "filter_stories": "제작 대상 선별",
    "create_scripts": "대본과 제목 작성",
    "optimize_story": "대본 다듬기",
    "create_scenes": "장면과 클립 구성",
    "create_images": "세로 카드 제작",
    "create_assets": "클립 JSON과 미리보기 조립",
    "update_watermark": "결과 저장과 최종 검사",
}


def emit(message):
    path = os.environ.get("SHORTS_PROGRESS")
    if path:
        with Path(path).open("a", encoding="utf-8") as stream:
            stream.write(message + "\n")


def event(stage, status, detail=""):
    number = list(LABELS).index(stage) + 1
    suffix = f" · {detail}" if detail else ""
    emit(f"[{number:02d}/{len(LABELS)}] {status}  {LABELS[stage]} ({stage}){suffix}")


class PublicError(RuntimeError):
    """Only locally written, content-free failure descriptions are allowed."""
