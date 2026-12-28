"""여러 명령에 공통으로 필요한 오류 처리와 실행 로그."""

import functools
import logging
import os
import sys
import time
from collections.abc import Callable
from typing import ParamSpec, TypeVar

from budget_app.models import AppError

P = ParamSpec("P")
R = TypeVar("R")

logger = logging.getLogger("budget_app")
logger.setLevel(logging.INFO)
logger.propagate = False
logger.addHandler(logging.NullHandler())


def print_error(message: str, hint: str) -> None:
    print(f"[오류] {message}", file=sys.stderr)
    print(f"[힌트] {hint}", file=sys.stderr)


def handle_errors(func: Callable[P, int]) -> Callable[P, int]:
    """예외를 원인과 힌트로 출력하고 종료 코드로 바꾼다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> int:
        try:
            return func(*args, **kwargs)
        except AppError as error:
            print_error(error.message, error.hint)
        except (EOFError, KeyboardInterrupt):
            print(file=sys.stderr)
            print_error("실행이 중단되었습니다.", "명령을 다시 실행하세요.")
        except BrokenPipeError:
            # 출력을 받던 쪽이 먼저 닫혔다. 종료할 때 다시 쓰지 않도록 출력을 버린다.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError as error:
            print_error(
                f"파일을 처리할 수 없습니다: {error.filename} ({error.strerror})",
                "경로와 권한, 남은 디스크 용량을 확인하세요.",
            )
        except Exception as error:
            logger.exception("unexpected error")
            print_error(
                f"예상하지 못한 문제가 발생했습니다: {type(error).__name__}",
                "저장 폴더의 app.log에서 자세한 내용을 확인하세요.",
            )
        return 1

    return wrapper


def log_execution(func: Callable[P, R]) -> Callable[P, R]:
    """함수 이름, 성공 여부, 실행 시간을 로그에 남긴다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        started = time.perf_counter()
        status = "failed"
        try:
            result = func(*args, **kwargs)
            status = "ok"
            return result
        finally:
            elapsed = time.perf_counter() - started
            logger.info("%s %s %.3fs", func.__name__, status, elapsed)

    return wrapper
