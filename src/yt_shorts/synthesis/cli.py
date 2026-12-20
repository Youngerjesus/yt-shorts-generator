"""Command-line steps for a single local dataset."""

import sys
from pathlib import Path

from ..operations.progress import PublicError


def configure(parser):
    commands = parser.add_subparsers(dest="step", required=True)
    annotate = commands.add_parser("assess", help="장면의 관찰 조건과 품질 평가")
    annotate.add_argument("source", type=Path)
    annotate.add_argument("output", type=Path)
    annotate.add_argument(
        "--llm",
        choices=("openai",),
        required=True,
        help="미평가 장면을 OpenAI에 전송하고 비용 발생",
    )
    build = commands.add_parser("prepare", help="장면을 분리하고 검토할 후보 작성")
    build.add_argument("source", type=Path)
    build.add_argument("--variants", type=int, choices=(1, 2, 3), default=1)
    build.add_argument(
        "--limit", type=int, help="최종 평가용을 포함해 남길 장면 수 상한"
    )
    judge_cmd = commands.add_parser("judge", help="그림 판정 및 실패 후보 재작성")
    mode = judge_cmd.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", type=Path, help="후보별 가상 판정 JSON 파일")
    mode.add_argument(
        "--openai-images",
        type=Path,
        help="이 폴더의 그림과 장면을 OpenAI에 전송하고 비용 발생",
    )
    judge_cmd.add_argument("--max-attempts", type=int, choices=range(1, 11), default=3)
    review = commands.add_parser("review", help="그림을 확인한 결과 등록")
    refine = commands.add_parser("refine", help="수정 요청에서 새 후보 작성")
    save = commands.add_parser("export", help="채택한 사례만 학습용 JSONL로 저장")
    for command in (build, review, refine, judge_cmd, save):
        command.add_argument("run", type=Path, help="합성 작업 폴더")
    for command in (build, refine):
        command.add_argument(
            "--llm",
            choices=("off", "openai"),
            default="off",
            help="openai 선택 시 입력을 외부로 전송하고 비용 발생",
        )
    review.add_argument("id", help="candidates.jsonl의 후보 ID")
    review.add_argument("decision", choices=("accept", "reject", "revise"))
    review.add_argument("--image-id", required=True, help="검토한 이미지의 로컬 식별자")
    review.add_argument("--feedback")
    review.add_argument("--replacement")
    save.add_argument("out", type=Path, help="결과를 저장할 새 폴더")


def run_command(args):
    from .workflow import Review, Run, assess, export, prepare

    print("이미지 생성 SKIP", file=sys.stderr)
    try:
        if args.step == "assess":
            count = assess(args.source, args.output)
            print(f"장면 평가 결과 {count}건 추가")
        elif args.step == "prepare":
            if args.limit is not None and args.limit < 1:
                raise PublicError("--limit은 1 이상이어야 합니다.")
            count = prepare(args.source, args.run, args.variants, args.llm, args.limit)
            print(f"새 후보 {count}건 · candidates.jsonl")
        elif args.step == "judge":
            from .judge import judge

            stats = judge(
                Run(args.run),
                images=args.openai_images,
                simulate=args.simulate,
                max_attempts=args.max_attempts,
            )
            label = "모의 판정" if args.simulate else "이미지 판정"
            print(
                f"{label} · 새 통과 {stats['accept']}건 · 재작성 {stats['rewritten']}건 · 최종 탈락 {stats['reject']}건 · 대기 {stats['waiting']}건"
            )
        elif args.step == "review":
            Run(args.run).review(
                Review(
                    id=args.id,
                    decision=args.decision,
                    image_id=args.image_id,
                    feedback=args.feedback,
                    replacement=args.replacement,
                )
            )
            print("검토 결과 저장 완료")
        elif args.step == "refine":
            count = Run(args.run).refine(args.llm)
            print(f"수정 후보 {count}건 · candidates.jsonl")
        else:
            report = export(Run(args.run), args.out)
            counts = report["exported"]
            if report["simulation"]:
                print("모의 결과 · preview- 파일만 저장")
            print(
                f"학습 {counts['train']}건 · 검증 {counts['validation']}건 · 미검토 {report['pending']}건"
            )
    except PublicError as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("입력 형식, 작업 폴더와 이미지 식별자를 확인하세요.", file=sys.stderr)
        return 2
    return 0
