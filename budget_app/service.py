"""가계부의 규칙. 저장소를 조합하고, 화면 출력은 하지 않는다."""

from pathlib import Path

from budget_app.storage import BudgetStore, CategoryStore, TransactionRepository

DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "etc")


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
