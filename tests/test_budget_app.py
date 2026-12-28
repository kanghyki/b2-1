import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from budget_app.cli import main
from budget_app.models import AppError, Transaction, parse_date
from budget_app.storage import read_jsonl


class BudgetAppTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data_dir = self.root / "data"
        self.data_file = self.data_dir / "transactions.jsonl"

    def run_app(self, *args: str, inputs: tuple[str, ...] = ()) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch("builtins.input", side_effect=[*inputs, EOFError]),
            mock.patch("budget_app.cli.configure_logging"),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = main([*args, "--data-dir", str(self.data_dir)])
        return code, out.getvalue(), err.getvalue()

    def add(self, date: str, type: str, category: str, amount: str, memo: str = "", tags: str = "") -> None:
        code, _, err = self.run_app("add", inputs=(date, type, category, amount, memo, tags))
        self.assertEqual(code, 0, err)

    def add_samples(self) -> None:
        self.add("2024-01-15", "expense", "food", "15000", "점심", "meal")
        self.add("2024-01-14", "income", "salary", "3000000")
        self.add("2024-02-01", "expense", "rent", "150000")

    def listed_ids(self, *args: str) -> list[str]:
        _, out, _ = self.run_app(*args)
        return [line.split(" | ")[0] for line in out.splitlines() if line.startswith("TX-")]

    def test_add_asks_again_after_invalid_input(self) -> None:
        inputs = ("2024-13-40", "2024-01-15", "expense", "none", "food", "-1", "100", "", "")
        code, out, err = self.run_app("add", inputs=inputs)
        self.assertEqual(code, 0)
        self.assertIn("id=TX-000001", out)
        self.assertEqual(err.count("[오류]"), 3)

    def test_parse_date_rejects_other_iso_formats(self) -> None:
        for text in ("20240115", "2024-1-5", "2023-02-29", ""):
            with self.subTest(text), self.assertRaises(AppError):
                parse_date(text)

    def test_list_is_newest_first_and_limited(self) -> None:
        self.add_samples()
        self.assertEqual(self.listed_ids("list"), ["TX-000003", "TX-000001", "TX-000002"])
        self.assertEqual(self.listed_ids("list", "--limit", "1"), ["TX-000003"])

    def test_search_conditions(self) -> None:
        self.add_samples()
        cases = {
            ("--from", "2024-01-15", "--to", "2024-01-31"): ["TX-000001"],
            ("--category", "rent"): ["TX-000003"],
            ("--type", "expense"): ["TX-000003", "TX-000001"],
            ("--q", "점심"): ["TX-000001"],
            ("--tag", "meal"): ["TX-000001"],
            ("--tag", "meal", "--type", "income"): [],
        }
        for options, expected in cases.items():
            with self.subTest(options):
                self.assertEqual(self.listed_ids("search", *options), expected)

    def test_update_changes_only_given_fields(self) -> None:
        self.add_samples()
        code, out, _ = self.run_app("update", "--id", "TX-000001", "--amount", "20000", "--tags", "")
        self.assertEqual(code, 0)
        self.assertIn("TX-000001 | 2024-01-15 | expense | food | 20000 | 점심\n", out)

    def test_missing_id_is_an_error(self) -> None:
        self.add_samples()
        for args in (("delete", "--id", "TX-9"), ("update", "--id", "TX-9", "--memo", "x")):
            with self.subTest(args):
                code, _, err = self.run_app(*args)
                self.assertNotEqual(code, 0)
                self.assertIn("없는 데이터", err)

    def test_delete(self) -> None:
        self.add_samples()
        self.assertEqual(self.run_app("delete", "--id", "TX-000001")[0], 0)
        self.assertEqual(self.listed_ids("list"), ["TX-000003", "TX-000002"])

    def test_original_remains_when_rewrite_fails(self) -> None:
        self.add_samples()
        before = self.data_file.read_bytes()
        with mock.patch("budget_app.storage.os.replace", side_effect=OSError(28, "No space")):
            code, _, _ = self.run_app("delete", "--id", "TX-000001")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.data_file.read_bytes(), before)
        self.assertEqual(list(self.data_dir.glob("*.tmp")), [])

    def test_summary_with_budget(self) -> None:
        self.add_samples()
        self.run_app("budget", "set", "--month", "2024-01", "--amount", "10000")
        _, out, _ = self.run_app("summary", "--month", "2024-01")
        for text in ("총 수입: 3000000원", "총 지출: 15000원", "잔액: 2985000원", "150.0%", "[경고]", "1) food"):
            self.assertIn(text, out)
        self.assertIn("[데이터 없음]", self.run_app("summary", "--month", "2030-01")[1])

    def test_category_in_use_cannot_be_removed(self) -> None:
        self.add_samples()
        self.assertNotEqual(self.run_app("category", "remove", inputs=("food",))[0], 0)
        self.assertEqual(self.run_app("category", "remove", inputs=("etc",))[0], 0)
        out = self.run_app("category", "list")[1]
        self.assertIn("- food\n", out)
        self.assertNotIn("- etc\n", out)

    def test_export_then_import(self) -> None:
        self.add("2024-01-15", "expense", "food", "15000", '점심, "김밥"', "a,b")
        path = self.root / "out.csv"
        self.assertNotEqual(self.run_app("export", "--out", str(path))[0], 0)
        self.assertIn("(1 records)", self.run_app("export", "--out", str(path), "--month", "2024-01")[1])
        with path.open("a", encoding="utf-8") as file:
            file.write("2024-01-16,expense,none,100,,\n")
        self.assertIn("imported=1, skipped=1", self.run_app("import", "--from", str(path))[1])
        first, second = read_jsonl(self.data_file, Transaction.from_dict)
        self.assertEqual((first.memo, first.tags), (second.memo, second.tags))
        self.assertNotEqual(first.id, second.id)

    def test_export_does_not_overwrite_storage(self) -> None:
        self.add_samples()
        before = self.data_file.read_bytes()
        code, _, _ = self.run_app("export", "--out", str(self.data_file), "--month", "2024-01")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.data_file.read_bytes(), before)

    def test_broken_line_is_reported_without_traceback(self) -> None:
        self.add_samples()
        with self.data_file.open("a", encoding="utf-8") as file:
            file.write("{broken\n")
        code, _, err = self.run_app("list")
        self.assertNotEqual(code, 0)
        self.assertIn("4번째 줄", err)
        self.assertNotIn("Traceback", err)

    def test_read_jsonl_reads_only_requested_lines(self) -> None:
        self.add_samples()
        with self.data_file.open("a", encoding="utf-8") as file:
            file.write("{broken\n")
        # 네 번째 줄이 깨져 있어도, 아직 읽지 않았으므로 첫 거래를 받을 수 있다.
        records = read_jsonl(self.data_file, Transaction.from_dict)
        self.assertEqual(next(records).id, "TX-000001")
        records.close()


if __name__ == "__main__":
    unittest.main()
