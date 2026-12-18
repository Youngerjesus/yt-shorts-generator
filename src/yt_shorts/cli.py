"""Command-line entry points. Only validation runs in the public version."""

import argparse
import sys
from pathlib import Path

from .contract import read
from .pipeline import Generator, import_assets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="쇼츠와 Figma 사이의 데이터 형식 검사")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("check", "공개 작업 파일 검사"),
        ("generate", "소재에서 쇼츠 생성 (구현 필요)"),
        ("import", "기존 결과 변환 (구현 필요)"),
    ):
        commands.add_parser(name, help=description).add_argument("source", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            shorts = read(args.source)
            print(f"형식 확인 완료 · 클립 {len(shorts.clips)}개")
        elif args.command == "generate":
            print(Generator().generate(args.source).to_json())
        else:
            print(import_assets(args.source).to_json())
    except NotImplementedError:
        print("공개 버전에는 이 단계의 구현이 없습니다.", file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print("입력 파일이나 작업 형식을 확인하세요.", file=sys.stderr)
        return 2
    return 0
