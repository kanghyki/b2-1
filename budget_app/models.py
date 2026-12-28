"""데이터 구조와 입력 검증. 파일이나 화면에 대해서는 알지 못한다."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

TRANSACTION_TYPES = ("income", "expense")


class AppError(Exception):
    """사용자에게 원인과 해결 힌트로 보여 줄 오류."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


def parse_date(text: str) -> str:
    text = text.strip()
    try:
        # fromisoformat은 20240115 같은 형식도 받으므로 자릿수를 먼저 확인한다.
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            raise ValueError
        date.fromisoformat(text)
    except ValueError:
        raise AppError("날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).", "예: 2024-01-15") from None
    return text


def parse_month(text: str) -> str:
    text = text.strip()
    try:
        parse_date(f"{text}-01")
    except AppError:
        raise AppError("월 형식이 올바르지 않습니다 (YYYY-MM).", "예: 2024-01") from None
    return text


def parse_type(text: str) -> str:
    text = text.strip()
    if text not in TRANSACTION_TYPES:
        raise AppError(f"허용되지 않은 타입입니다: {text}", "income 또는 expense를 입력하세요.")
    return text


def parse_positive_int(text: str) -> int:
    text = text.strip()
    if not re.fullmatch(r"[0-9]{1,15}", text) or int(text) == 0:
        raise AppError(
            f"1 이상의 정수가 아닙니다: {text}",
            "쉼표나 단위 없이 15자리 이하 숫자만 입력하세요. 예: 15000",
        )
    return int(text)


def parse_category(text: str) -> str:
    text = text.strip()
    if not text or not text.isprintable():
        raise AppError("카테고리명이 비어 있거나 올바르지 않습니다.", "예: food")
    return text


def parse_tags(text: str) -> tuple[str, ...]:
    """쉼표로 나누고, 빈 값과 중복을 뺀다."""
    names = (name.strip() for name in text.split(","))
    return tuple(dict.fromkeys(name for name in names if name))


@dataclass(frozen=True)
class Transaction:
    id: str
    type: str
    date: str
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()

    @property
    def number(self) -> int:
        return int(self.id.removeprefix("TX-"))

    @property
    def sort_key(self) -> tuple[str, int]:
        """최신순 정렬 기준. 날짜가 같으면 나중에 등록한 거래가 더 최신이다."""
        return (self.date, self.number)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "date": self.date,
            "amount": self.amount,
            "category": self.category,
            "memo": self.memo,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        """저장된 값도 입력과 같은 규칙으로 검증한다."""
        if not re.fullmatch(r"TX-[0-9]{1,15}", str(data["id"])):
            raise AppError(f"id 형식이 올바르지 않습니다: {data['id']}", "예: TX-000001")
        return cls(
            id=data["id"],
            type=parse_type(str(data["type"])),
            date=parse_date(str(data["date"])),
            amount=parse_positive_int(str(data["amount"])),
            category=parse_category(str(data["category"])),
            memo=str(data.get("memo", "")),
            tags=tuple(str(tag) for tag in data.get("tags", [])),
        )
