"""Local-only audit of a single selected story. Keep content out of Airflow logs."""

import json
from html import escape

from .language import EFFORT, MODEL
from .progress import LABELS


def snapshot(store, stage, summary, provider):
    if stage == "run_crawler":
        with store.connection() as db:
            raw = json.loads(
                db.execute("SELECT payload FROM queue WHERE stream='raw'").fetchone()[0]
            )
        stats = provider.collection
        return (
            f"후보 {stats['candidates']}건 · 중복 {stats['duplicates']}건 · 저장 {summary['count']}건",
            {"collection": stats, "title": raw["title"], "text": raw["text"]},
        )
    if stage == "get_high_watermark":
        return f"처리 위치 {summary['position']}", summary
    if stage == "fetch_new_raw_stories":
        ids = [item for item, _ in store.items("raw")]
        return f"새 글 {len(ids)}건", {"items": ids}
    if stage in {"update_high_watermark", "update_watermark"}:
        stream = "raw" if stage == "update_high_watermark" else "ready"
        position = store.position(stream)
        suffix = f" · 클립 {summary['clips']}개 검사 통과" if "clips" in summary else ""
        return f"{stream} 처리 위치 {position}{suffix}", {"position": position}
    with store.connection() as db:
        row = db.execute(
            "SELECT payload FROM results WHERE stage=?", (stage,)
        ).fetchone()
    output = json.loads(row[0])
    if stage == "preprocess_stories":
        return f"본문 {len(output['text'])}자 · 이미지 설명 생략", output
    if stage == "identify_stories":
        mode = "이야기 판정 통과" if provider.language else "규칙으로 분리"
        return f"{len(output['sentences'])}문장 · {mode}", {
            "sentences": output["sentences"]
        }
    if stage == "assess_stories":
        return ("모델 평가 완료" if provider.language else "제목과 문장 유무 확인"), {
            "valid": output["valid"]
        }
    if stage == "finalize_stories":
        return f"{output['sentence_count']}문장 저장", {
            "sentence_count": output["sentence_count"]
        }
    if stage == "filter_stories":
        return "제작 대상 1건", {"valid": output["valid"]}
    if stage in {"create_scripts", "optimize_story"}:
        return f"대본 {len(' '.join(output['script']))}자", output
    if stage == "create_scenes":
        return f"자막 클립 {len(output['slides'])}개", {"slides": output["slides"]}
    return f"클립 {len(output['clips'])}개", {"clips": len(output["clips"])}


def record_step(store, stage, summary, elapsed, provider, *, skipped=False):
    if skipped:
        detail, output = "텍스트 전용 실행 · 이미지 파일 및 API 호출 없음", {}
    else:
        detail, output = snapshot(store, stage, summary, provider)
    step = dict(
        stage=stage,
        status="skipped" if skipped else "success",
        label=LABELS[stage],
        seconds=round(elapsed, 3),
        detail=detail,
        summary=summary,
        output=output,
        calls=provider.language.events if provider and provider.language else [],
    )
    (store.path.parent / f"{stage}.json").write_text(
        json.dumps(step, ensure_ascii=False), encoding="utf-8"
    )
    return detail


FIELDS = {
    "title": "제목",
    "text": "본문",
    "sentences": "문장",
    "script": "대본",
    "slides": "클립별 자막",
    "reason": "이유",
    "story_type": "이야기 유형",
    "score": "점수 (5점 만점)",
    "eligible": "제작 적합",
    "is_story": "이야기 여부",
    "keep": "선별 통과",
    "choice": "선택",
    "first": "후보 1",
    "second": "후보 2",
    "scenes": "장면",
    "narrations": "클립",
    "valid": "통과",
    "items": "게시물 번호",
    "position": "처리 위치",
    "sentence_count": "문장 수",
    "clips": "클립 수",
}


def fields(data):
    rows = []
    for key, value in data.items():
        if key == "collection":
            c = value
            rows.append(f"""<p>로컬 {escape(c["format"].upper())} {c["characters"]}자 · 게시물 {c["articles"]}건
            · 본문에서 제외한 요소 {c["removed_elements"]}개 · 이미지 {c["images"]}개<br>
            선택한 글 재실행 · 공백 제외 {c["length"]}자 · 최소 {c["minimum"]}자</p>""")
            continue
        if isinstance(value, list):
            items = [(" ".join(v) if isinstance(v, list) else str(v)) for v in value]
            body = "<ol>" + "".join(f"<li>{escape(v)}</li>" for v in items) + "</ol>"
        else:
            if key == "choice":
                value = FIELDS[value]
            if isinstance(value, bool):
                value = "예" if value else "아니요"
            body = f"<p>{escape(str(value))}</p>"
        rows.append(f"<b>{escape(FIELDS[key])}</b>{body}")
    return "".join(rows)


def write_report(store, folder, stages):
    steps = [
        json.loads((store.path.parent / f"{stage}.json").read_text(encoding="utf-8"))
        for stage in stages
    ]
    count = sum(len(step["calls"]) for step in steps)
    report = {
        "model": MODEL if count else None,
        "effort": EFFORT if count else None,
        "calls": count,
        "steps": steps,
    }
    (folder / "process.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    mode = (
        f"{MODEL} · {EFFORT} · {count}회 호출" if count else "오프라인 · 모델 호출 없음"
    )
    sections = []
    for i, step in enumerate(steps, 1):
        calls = "".join(
            f"<h3>{escape(call['label'])} · {call['seconds']:.2f}초</h3>{fields(call['output'])}"
            for call in step["calls"]
        )
        expanded = " open" if i in {1, 4, 5, 6} else ""
        badge = " · SKIP" if step["status"] == "skipped" else ""
        sections.append(f"""<details{expanded}><summary>{i:02d}　{escape(step["label"])}{badge}
        <small>{escape(step["detail"])} · {step["seconds"]:.2f}초</small></summary>
        <section><code>{step["stage"]}</code>{fields(step["output"])}{calls}</section></details>""")
    html = f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>쇼츠 제작 과정</title>
<style>
body{{max-width:820px;margin:4rem auto;padding:0 5vw 8vh;background:#f6f6f1;color:#183735;font:16px/1.65 system-ui,sans-serif;overflow-wrap:anywhere}}
a,b,h3{{color:#096d61}}h1{{letter-spacing:-.05em;margin-bottom:0}}
details{{background:white;border:1px solid #d6e2da;border-radius:12px;margin:12px 0}}
summary{{padding:18px 22px;cursor:pointer;font-weight:700}}
small,code{{display:block;color:#45685f;font-weight:400}}small{{padding-left:20px}}
section{{border-top:1px solid #dde6df;padding:18px 24px}}code{{margin-bottom:14px}}
p,ol{{white-space:pre-wrap;margin:4px 0 16px}}h3{{border-top:1px dashed #c1d5d1;padding-top:14px}}
</style>
<nav><a href="index.html">자막 보기</a>　<a href="process.json">과정 JSON</a></nav>
<h1>쇼츠 제작 과정</h1><p>{len(steps)}단계 · {mode}</p>
<p>단계를 펼치면 처리 결과와 모델의 선택 이유를 볼 수 있습니다. 이 파일에는 원고와 중간 결과가 포함됩니다.</p>
<main>{"".join(sections)}</main></html>"""
    (folder / "process.html").write_text(html, encoding="utf-8")
