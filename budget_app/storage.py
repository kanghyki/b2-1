"""JSONL 파일 입출력. 한 줄에 레코드 하나를 저장한다."""

import json
import os
from collections.abc import Callable, Iterable, Iterator
from itertools import chain
from pathlib import Path
from typing import Any, TypeVar

from budget_app.models import (
    AppError,
    Transaction,
    parse_category,
    parse_month,
    parse_positive_int,
)

T = TypeVar("T")


def read_jsonl(path: Path, convert: Callable[[dict[str, Any]], T]) -> Iterator[T]:
    """한 줄씩 읽어 변환한 값을 넘긴다. 파일 전체를 메모리에 올리지 않는다."""
    if not path.exists():
        return
    with path.open("rb") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = convert(json.loads(line.decode("utf-8")))
            except (AppError, ValueError, KeyError, TypeError, AttributeError):
                raise AppError(
                    f"저장 파일을 읽을 수 없습니다: {path} {line_number}번째 줄",
                    "해당 줄의 내용을 고치거나 지운 뒤 다시 실행하세요.",
                ) from None
            yield record


def to_line(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False) + "\n"


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    """임시 파일에 모두 쓴 뒤 교체한다. 도중에 실패하면 원본이 그대로 남는다."""
    temp_path = path.with_name(path.name + ".tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as file:
            for record in records:
                file.write(to_line(record))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("ab+") as file:
        # 마지막 줄에 줄바꿈이 없으면 새 레코드가 그 줄에 붙으므로 먼저 채운다.
        if file.seek(0, os.SEEK_END) > 0:
            file.seek(-1, os.SEEK_END)
            if file.read(1) != b"\n":
                file.write(b"\n")
        file.write(to_line(record).encode("utf-8"))
        file.flush()
        os.fsync(file.fileno())


class TransactionRepository:
    def __init__(self, path: Path) -> None:
        self.path = path

    def iter_all(self) -> Iterator[Transaction]:
        return read_jsonl(self.path, Transaction.from_dict)

    def find(self, transaction_id: str) -> Transaction | None:
        return next((tx for tx in self.iter_all() if tx.id == transaction_id), None)

    def next_number(self) -> int:
        return max((tx.number for tx in self.iter_all()), default=0) + 1

    def add(self, transaction: Transaction) -> None:
        append_jsonl(self.path, transaction.to_dict())

    def add_many(self, transactions: Iterable[Transaction]) -> None:
        """모두 저장하거나, 도중에 실패하면 하나도 저장하지 않는다."""
        self._rewrite(chain(self.iter_all(), transactions))

    def update(self, changed: Transaction) -> None:
        self._rewrite(changed if tx.id == changed.id else tx for tx in self.iter_all())

    def delete(self, transaction_id: str) -> None:
        self._rewrite(tx for tx in self.iter_all() if tx.id != transaction_id)

    def _rewrite(self, transactions: Iterable[Transaction]) -> None:
        write_jsonl(self.path, (tx.to_dict() for tx in transactions))


class CategoryStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def names(self) -> list[str]:
        return list(read_jsonl(self.path, lambda data: parse_category(data["name"])))

    def save(self, names: Iterable[str]) -> None:
        write_jsonl(self.path, ({"name": name} for name in names))


class BudgetStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def amounts(self) -> dict[str, int]:
        """월을 키로, 예산 금액을 값으로 돌려준다."""
        return dict(
            read_jsonl(
                self.path,
                lambda data: (
                    parse_month(data["month"]),
                    parse_positive_int(str(data["amount"])),
                ),
            )
        )

    def set(self, month: str, amount: int) -> None:
        amounts = self.amounts() | {month: amount}
        write_jsonl(
            self.path,
            ({"month": key, "amount": value} for key, value in sorted(amounts.items())),
        )
