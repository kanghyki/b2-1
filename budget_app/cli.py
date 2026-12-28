"""명령 해석, 대화형 입력, 화면 출력."""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NoReturn, TypeVar

from budget_app.decorators import handle_errors, log_execution, logger, print_error
from budget_app.models import (
    AppError,
    Transaction,
    parse_category,
    parse_date,
    parse_month,
    parse_positive_int,
    parse_tags,
    parse_type,
)
from budget_app.service import BudgetService, SearchFilter

T = TypeVar("T")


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


def ask(label: str, parse: Callable[[str], T]) -> T:
    """올바른 값이 들어올 때까지 다시 입력받는다."""
    while True:
        try:
            return parse(input(f"{label}: "))
        except AppError as error:
            print_error(error.message, error.hint)


def print_transactions(transactions: Sequence[Transaction]) -> None:
    if not transactions:
        print("[데이터 없음] 조건에 맞는 거래가 없습니다.")
    for tx in transactions:
        memo = " ".join(tx.memo.split())
        columns = [tx.id, tx.date, f"{tx.type:<7}", tx.category, str(tx.amount), memo]
        if tx.tags:
            columns.append(" ".join(f"#{tag}" for tag in tx.tags))
        print(" | ".join(columns).rstrip())


@log_execution
def category_add(args: argparse.Namespace, service: BudgetService) -> None:
    name = ask("카테고리명", parse_category)
    service.add_category(name)
    print(f"[저장 완료] category={name}")


@log_execution
def category_list(args: argparse.Namespace, service: BudgetService) -> None:
    for name in service.categories.names():
        print(f"- {name}")


@log_execution
def category_remove(args: argparse.Namespace, service: BudgetService) -> None:
    name = ask("삭제할 카테고리명", parse_category)
    service.remove_category(name)
    print(f"[삭제 완료] category={name}")


@log_execution
def add(args: argparse.Namespace, service: BudgetService) -> None:
    transaction = service.add_transaction(
        date=ask("날짜(YYYY-MM-DD)", parse_date),
        type=ask("타입(income/expense)", parse_type),
        category=ask(
            "카테고리", lambda text: service.require_category(parse_category(text))
        ),
        amount=ask("금액(양수)", parse_positive_int),
        memo=ask("메모(선택)", str.strip),
        tags=ask("태그(쉼표로 구분, 없으면 엔터)", parse_tags),
    )
    print(f"[저장 완료] id={transaction.id}")


@log_execution
def list_transactions(args: argparse.Namespace, service: BudgetService) -> None:
    print_transactions(service.list_recent(args.limit))


@log_execution
def search(args: argparse.Namespace, service: BudgetService) -> None:
    condition = SearchFilter(
        date_from=args.date_from,
        date_to=args.date_to,
        category=args.category,
        type=args.type,
        keyword=args.q,
        tag=args.tag,
    )
    print_transactions(service.search(condition))


@log_execution
def update(args: argparse.Namespace, service: BudgetService) -> None:
    fields = ("date", "type", "category", "amount", "memo", "tags")
    # 빈 문자열은 메모나 태그를 지우는 값이므로, 입력하지 않은 None만 뺀다.
    changes = {
        name: getattr(args, name) for name in fields if getattr(args, name) is not None
    }
    if not changes:
        raise AppError("수정할 항목이 없습니다.", "예: update --id TX-000001 --amount 20000")
    transaction = service.update_transaction(args.id, changes)
    print(f"[수정 완료] id={transaction.id}")
    print_transactions([transaction])


@log_execution
def delete(args: argparse.Namespace, service: BudgetService) -> None:
    service.delete_transaction(args.id)
    print(f"[삭제 완료] id={args.id}")


@log_execution
def budget_set(args: argparse.Namespace, service: BudgetService) -> None:
    service.budgets.set(args.month, args.amount)
    print(f"[저장 완료] {args.month} 예산 {args.amount}원")


@log_execution
def summary(args: argparse.Namespace, service: BudgetService) -> None:
    result = service.summarize(args.month, args.top)
    if result.count == 0:
        print(f"[데이터 없음] {args.month}에 등록된 거래가 없습니다.")
    else:
        print(f"총 수입: {result.income}원")
        print(f"총 지출: {result.expense}원")
        print(f"잔액: {result.balance}원")
    if result.budget is not None:
        rate = result.expense / result.budget * 100
        print(f"예산: {result.budget}원 (사용률 {rate:.1f}%)")
        if result.expense > result.budget:
            print(f"[경고] 예산을 {result.expense - result.budget}원 초과했습니다.")
    if result.top_expenses:
        print(f"지출 TOP {args.top}")
        for rank, (category, amount) in enumerate(result.top_expenses, start=1):
            print(f"{rank}) {category} {amount}원")


@log_execution
def export_csv(args: argparse.Namespace, service: BudgetService) -> None:
    has_period = args.date_from is not None and args.date_to is not None
    if (args.date_from or args.date_to) and not has_period:
        raise AppError("기간의 한쪽만 입력했습니다.", "--from과 --to를 함께 입력하세요.")
    if args.month is None and not has_period:
        raise AppError(
            "내보낼 조건이 없습니다.",
            "--month YYYY-MM 또는 --from YYYY-MM-DD --to YYYY-MM-DD를 입력하세요.",
        )
    condition = SearchFilter(
        month=args.month, date_from=args.date_from, date_to=args.date_to
    )
    count = service.export_csv(args.out, condition)
    print(f"[완료] {args.out} ({count} records)")


@log_execution
def import_csv(args: argparse.Namespace, service: BudgetService) -> None:
    result = service.import_csv(args.source)
    for line_number, reason in result.skipped:
        print(f"[건너뜀] {line_number}번째 줄: {reason}", file=sys.stderr)
    print(f"[완료] imported={result.imported}, skipped={len(result.skipped)}")


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(prog="python -m budget_app", description="콘솔 가계부")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(group: Any, name: str, handler: Callable[..., None], text: str) -> ArgumentParser:
        child = group.add_parser(name, help=text, description=text)
        child.set_defaults(handler=handler)
        return child

    command(commands, "add", add, "거래를 대화형으로 추가한다")

    child = command(commands, "list", list_transactions, "거래를 최신순으로 출력한다")
    child.add_argument(
        "--limit", type=parse_positive_int, default=10, metavar="N", help="출력할 건수 (기본값: 10)"
    )

    child = command(commands, "search", search, "조건에 맞는 거래를 최신순으로 출력한다")
    add_period_arguments(child)
    child.add_argument("--category", metavar="NAME", help="카테고리")
    child.add_argument("--type", type=parse_type, metavar="TYPE", help="income 또는 expense")
    child.add_argument("--q", metavar="TEXT", help="메모에 포함된 문자열")
    child.add_argument("--tag", metavar="TAG", help="태그")

    child = command(commands, "update", update, "거래에서 지정한 항목만 수정한다")
    child.add_argument("--id", required=True, metavar="ID", help="거래 id")
    child.add_argument("--date", type=parse_date, metavar="YYYY-MM-DD", help="날짜")
    child.add_argument("--type", type=parse_type, metavar="TYPE", help="income 또는 expense")
    child.add_argument("--category", type=parse_category, metavar="NAME", help="카테고리")
    child.add_argument("--amount", type=parse_positive_int, metavar="N", help="금액")
    child.add_argument("--memo", type=str.strip, metavar="TEXT", help="메모 (빈 문자열이면 지운다)")
    child.add_argument(
        "--tags", type=parse_tags, metavar="A,B", help="태그 전체를 교체한다 (빈 문자열이면 지운다)"
    )

    child = command(commands, "delete", delete, "거래를 삭제한다")
    child.add_argument("--id", required=True, metavar="ID", help="거래 id")

    child = command(commands, "summary", summary, "월별 합계와 카테고리별 지출을 출력한다")
    add_month_argument(child, required=True)
    child.add_argument(
        "--top", type=parse_positive_int, default=3, metavar="N", help="지출 순위 개수 (기본값: 3)"
    )

    group = commands.add_parser("budget", help="예산을 관리한다", description="예산을 관리한다")
    children = group.add_subparsers(dest="subcommand", required=True, metavar="subcommand")
    child = command(children, "set", budget_set, "월 예산을 저장한다")
    add_month_argument(child, required=True)
    child.add_argument(
        "--amount", type=parse_positive_int, required=True, metavar="N", help="예산 금액"
    )

    group = commands.add_parser(
        "category", help="카테고리를 관리한다", description="카테고리를 관리한다"
    )
    children = group.add_subparsers(dest="subcommand", required=True, metavar="subcommand")
    command(children, "add", category_add, "카테고리를 대화형으로 추가한다")
    command(children, "list", category_list, "카테고리 목록을 출력한다")
    command(children, "remove", category_remove, "사용하지 않는 카테고리를 대화형으로 삭제한다")

    child = command(commands, "import", import_csv, "CSV의 거래를 일괄 등록한다")
    child.add_argument(
        "--from", dest="source", type=Path, required=True, metavar="CSV", help="가져올 CSV 경로"
    )

    child = command(commands, "export", export_csv, "조건에 맞는 거래를 CSV로 저장한다")
    child.add_argument("--out", type=Path, required=True, metavar="CSV", help="저장할 CSV 경로")
    add_month_argument(child, required=False)
    add_period_arguments(child)

    return parser


def add_month_argument(parser: ArgumentParser, required: bool) -> None:
    parser.add_argument(
        "--month", type=parse_month, required=required, metavar="YYYY-MM", help="대상 월"
    )


def add_period_arguments(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--from", dest="date_from", type=parse_date, metavar="YYYY-MM-DD", help="시작 날짜 (포함)"
    )
    parser.add_argument(
        "--to", dest="date_to", type=parse_date, metavar="YYYY-MM-DD", help="종료 날짜 (포함)"
    )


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
