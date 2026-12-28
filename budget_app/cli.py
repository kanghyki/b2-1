"""명령 해석, 대화형 입력, 화면 출력."""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NoReturn

from budget_app.decorators import handle_errors, logger
from budget_app.models import (
    AppError,
)
from budget_app.service import BudgetService


class ArgumentParser(argparse.ArgumentParser):
    """모든 명령에 --help와 --data-dir를 넣고, 오류를 AppError로 바꾼다."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(add_help=False, allow_abbrev=False, **kwargs)
        self.add_argument("--help", action="help", help="사용 방법을 출력한다")
        self.add_argument(
            "--data-dir",
            type=Path,
            default=argparse.SUPPRESS,
            metavar="DIR",
            help="저장 폴더 (기본값: ./data)",
        )

    def error(self, message: str) -> NoReturn:
        raise AppError(f"명령을 해석할 수 없습니다: {message}", f"사용 방법: {self.prog} --help")


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(prog="python -m budget_app", description="콘솔 가계부")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(group: Any, name: str, handler: Callable[..., None], text: str) -> ArgumentParser:
        child = group.add_parser(name, help=text, description=text)
        child.set_defaults(handler=handler)
        return child

    return parser


def configure_logging(path: Path) -> None:
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)


@handle_errors
def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = BudgetService(getattr(args, "data_dir", Path("data")))
    if service.initialize():
        print(f"[초기화] {service.data_dir}에 기본 카테고리를 만들었습니다.", file=sys.stderr)
    configure_logging(service.data_dir / "app.log")
    args.handler(args, service)
    sys.stdout.flush()
    return 0
