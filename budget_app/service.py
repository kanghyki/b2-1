"""가계부의 규칙. 저장소를 조합하고, 화면 출력은 하지 않는다."""

import csv
import heapq
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from budget_app.models import (
    AppError,
    Transaction,
    parse_category,
    parse_date,
    parse_positive_int,
    parse_tags,
    parse_type,
)
from budget_app.storage import BudgetStore, CategoryStore, TransactionRepository

DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "etc")
CSV_COLUMNS = ("date", "type", "category", "amount", "memo", "tags")
REQUIRED_COLUMNS = ("date", "type", "category", "amount")


@dataclass(frozen=True)
class SearchFilter:
    """값이 None인 조건은 검사하지 않는다."""

    month: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    category: str | None = None
    type: str | None = None
    keyword: str | None = None
    tag: str | None = None

    def __post_init__(self) -> None:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise AppError(
                "시작 날짜가 종료 날짜보다 늦습니다.", "--from과 --to의 순서를 확인하세요."
            )

    def matches(self, tx: Transaction) -> bool:
        return (
            (self.date_from is None or tx.date >= self.date_from)
            and (self.month is None or tx.date.startswith(self.month))
            and (self.date_to is None or tx.date <= self.date_to)
            and (self.category is None or tx.category == self.category)
            and (self.type is None or tx.type == self.type)
            and (self.keyword is None or self.keyword.casefold() in tx.memo.casefold())
            and (self.tag is None or self.tag in tx.tags)
        )


@dataclass(frozen=True)
class MonthlySummary:
    count: int
    income: int
    expense: int
    top_expenses: list[tuple[str, int]]
    budget: int | None

    @property
    def balance(self) -> int:
        return self.income - self.expense


@dataclass
class ImportResult:
    imported: int = 0
    skipped: list[tuple[int, str]] = field(default_factory=list)


class BudgetService:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.transactions = TransactionRepository(data_dir / "transactions.jsonl")
        self.categories = CategoryStore(data_dir / "categories.jsonl")
        self.budgets = BudgetStore(data_dir / "budgets.jsonl")

    def initialize(self) -> bool:
        """저장 파일을 준비한다. 기본 카테고리를 만들었으면 True를 돌려준다."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for store in (self.transactions, self.categories, self.budgets):
            store.path.touch()
        if self.categories.names():
            return False
        self.categories.save(DEFAULT_CATEGORIES)
        return True

    def add_category(self, name: str) -> None:
        names = self.categories.names()
        if name in names:
            raise AppError(f"이미 등록된 카테고리입니다: {name}", "category list로 확인하세요.")
        self.categories.save([*names, name])

    def remove_category(self, name: str) -> None:
        self.require_category(name)
        if any(tx.category == name for tx in self.transactions.iter_all()):
            raise AppError(
                f"사용 중인 카테고리는 삭제할 수 없습니다: {name}",
                f"search --category {name}으로 찾아 거래를 먼저 수정하거나 삭제하세요.",
            )
        self.categories.save(item for item in self.categories.names() if item != name)

    def require_category(self, name: str) -> str:
        names = self.categories.names()
        if name not in names:
            raise AppError(
                f"등록되지 않은 카테고리입니다: {name}",
                f"등록된 카테고리: {', '.join(names)}. 새로 등록하려면 category add를 실행하세요.",
            )
        return name

    def add_transaction(
        self,
        *,
        date: str,
        type: str,
        category: str,
        amount: int,
        memo: str,
        tags: tuple[str, ...],
    ) -> Transaction:
        self.require_category(category)
        transaction = Transaction(
            id=format_id(self.transactions.next_number()),
            type=type,
            date=date,
            amount=amount,
            category=category,
            memo=memo,
            tags=tags,
        )
        self.transactions.add(transaction)
        return transaction

    def list_recent(self, limit: int) -> list[Transaction]:
        """전체를 정렬하지 않고, 읽는 동안 가장 최신인 limit건만 메모리에 둔다."""
        return heapq.nlargest(
            limit, self.transactions.iter_all(), key=lambda tx: tx.sort_key
        )

    def iter_matching(self, condition: SearchFilter) -> Iterator[Transaction]:
        for tx in self.transactions.iter_all():
            if condition.matches(tx):
                yield tx

    def search(self, condition: SearchFilter) -> list[Transaction]:
        """조건에 맞는 거래만 모아 최신순으로 정렬한다."""
        return sorted(
            self.iter_matching(condition), key=lambda tx: tx.sort_key, reverse=True
        )

    def get_transaction(self, transaction_id: str) -> Transaction:
        transaction = self.transactions.find(transaction_id)
        if transaction is None:
            raise AppError(f"없는 데이터입니다: id={transaction_id}", "list로 id를 확인하세요.")
        return transaction

    def update_transaction(
        self, transaction_id: str, changes: dict[str, Any]
    ) -> Transaction:
        current = self.get_transaction(transaction_id)
        if "category" in changes:
            self.require_category(changes["category"])
        changed = replace(current, **changes)
        self.transactions.update(changed)
        return changed

    def delete_transaction(self, transaction_id: str) -> None:
        self.get_transaction(transaction_id)
        self.transactions.delete(transaction_id)

    def summarize(self, month: str, top: int) -> MonthlySummary:
        """한 번 읽으면서 합계만 누적한다."""
        count = 0
        income = 0
        expenses: Counter[str] = Counter()
        for tx in self.iter_matching(SearchFilter(month=month)):
            count += 1
            if tx.type == "income":
                income += tx.amount
            else:
                expenses[tx.category] += tx.amount
        return MonthlySummary(
            count=count,
            income=income,
            expense=expenses.total(),
            top_expenses=expenses.most_common(top),
            budget=self.budgets.amounts().get(month),
        )

    def export_csv(self, path: Path, condition: SearchFilter) -> int:
        """조건에 맞는 거래를 읽는 대로 CSV에 쓰고, 쓴 건수를 돌려준다."""
        if path.resolve().parent == self.data_dir.resolve():
            raise AppError(
                f"저장 폴더 안에는 내보낼 수 없습니다: {path}",
                "저장 데이터를 덮어쓰지 않도록 다른 폴더를 지정하세요.",
            )
        count = 0
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, CSV_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            for tx in self.iter_matching(condition):
                writer.writerow(tx.to_dict() | {"tags": ",".join(tx.tags)})
                count += 1
        return count

    def import_csv(self, path: Path) -> ImportResult:
        """올바른 행만 저장하고, 건너뛴 행은 줄 번호와 이유를 남긴다."""
        result = ImportResult()
        try:
            self.transactions.add_many(self._read_csv(path, result))
        except (UnicodeDecodeError, csv.Error):
            raise AppError(
                f"CSV를 읽을 수 없어 저장하지 않았습니다: {path}",
                "UTF-8로 저장된 CSV인지 확인하세요.",
            ) from None
        return result

    def _read_csv(self, path: Path, result: ImportResult) -> Iterator[Transaction]:
        categories = set(self.categories.names())
        number = self.transactions.next_number()
        # utf-8-sig는 일부 프로그램이 파일 앞에 붙이는 BOM을 제거한다.
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            missing = [
                name for name in REQUIRED_COLUMNS if name not in (reader.fieldnames or [])
            ]
            if missing:
                raise AppError(
                    f"CSV에 필수 컬럼이 없습니다: {', '.join(missing)}",
                    f"첫 줄에 헤더를 넣으세요: {','.join(CSV_COLUMNS)}",
                )
            for row in reader:
                try:
                    tx = parse_row(row, format_id(number), categories)
                except AppError as error:
                    result.skipped.append((reader.line_num, error.message))
                    continue
                yield tx
                number += 1
                result.imported += 1


def format_id(number: int) -> str:
    return f"TX-{number:06d}"


def parse_row(row: dict[Any, Any], new_id: str, categories: set[str]) -> Transaction:
    if None in row:
        raise AppError("값이 헤더보다 많습니다.", "쉼표가 있는 값은 큰따옴표로 감싸세요.")
    category = parse_category(row["category"] or "")
    if category not in categories:
        raise AppError(f"등록되지 않은 카테고리입니다: {category}", "category add로 등록하세요.")
    return Transaction(
        id=new_id,
        type=parse_type(row["type"] or ""),
        date=parse_date(row["date"] or ""),
        amount=parse_positive_int(row["amount"] or ""),
        category=category,
        memo=(row.get("memo") or "").strip(),
        tags=parse_tags(row.get("tags") or ""),
    )
