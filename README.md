# budget_app

수입과 지출을 기록하는 콘솔 가계부다. 데이터는 JSONL 파일에 저장한다.

## 실행 방법

Python 3.10 이상이 필요하다. 표준 라이브러리만 사용하므로 설치할 패키지와 환경변수는 없다. 레포 루트에서 실행한다.

```
python -m budget_app --help
python -m budget_app add
```

`python` 명령이 없는 환경에서는 `python3`를 쓴다. 모든 명령은 `--help`를 지원한다.

테스트는 아래 명령으로 실행한다.

```
python -m unittest
```

## 명령어

| 명령 | 예시 |
|---|---|
| `add` | `add` |
| `list` | `list --limit 5` |
| `search` | `search --from 2024-01-01 --to 2024-01-31 --category food` |
| `summary` | `summary --month 2024-01 --top 3` |
| `budget set` | `budget set --month 2024-01 --amount 500000` |
| `category add` | `category add` |
| `category list` | `category list` |
| `category remove` | `category remove` |
| `update` | `update --id TX-000001 --amount 20000` |
| `delete` | `delete --id TX-000001` |
| `import` | `import --from import.csv` |
| `export` | `export --out export.csv --month 2024-01` |

`add`, `category add`, `category remove`는 대화형으로 입력받는다. 나머지는 옵션으로 조건을 지정한다.

- `list`는 `--limit`을 생략하면 10건을 출력한다.
- `search`는 `--type`, `--q`(메모 문자열), `--tag`도 지원한다. 여러 조건을 쓰면 모두 만족하는 거래만 출력한다.
- `summary`는 `--top`을 생략하면 3개를 출력한다. 예산이 있으면 사용률을 출력하고, 초과하면 경고한다.
- `export`는 `--month`를 쓰거나 `--from`과 `--to`를 함께 써야 한다.

### update

`update`는 옵션 방식만 지원한다. `--id`는 필수이고, 지정한 항목만 바뀐다.

```
python -m budget_app update --id <id> [--date YYYY-MM-DD] [--type TYPE] [--category NAME] [--amount N] [--memo TEXT] [--tags A,B]
```

`--memo ""`나 `--tags ""`처럼 빈 문자열을 주면 값을 지운다. `--tags`는 태그 전체를 교체한다.

## 출력 예시

```
$ python -m budget_app add
날짜(YYYY-MM-DD): 2024-01-15
타입(income/expense): expense
카테고리: food
금액(양수): 45000
메모(선택): 점심
태그(쉼표로 구분, 없으면 엔터): meal
[저장 완료] id=TX-000001

$ python -m budget_app list --limit 3
TX-000001 | 2024-01-15 | expense | food | 45000 | 점심 | #meal
TX-000002 | 2024-01-14 | income  | salary | 3000000 |
TX-000003 | 2024-01-12 | expense | transport | 20000 |

$ python -m budget_app summary --month 2024-01 --top 3
총 수입: 3000000원
총 지출: 215000원
잔액: 2785000원
예산: 200000원 (사용률 107.5%)
[경고] 예산을 15000원 초과했습니다.
지출 TOP 3
1) rent 150000원
2) food 45000원
3) transport 20000원

$ python -m budget_app delete --id TX-000099
[오류] 없는 데이터입니다: id=TX-000099
[힌트] list로 id를 확인하세요.
```

정상 종료는 0, 오류 종료는 1을 돌려준다.

## 저장 파일

기본 저장 폴더는 실행 위치의 `./data`다. `--data-dir DIR`로 바꿀 수 있다. 폴더와 파일이 없으면 자동으로 만든다.

| 파일 | 내용 |
|---|---|
| `transactions.jsonl` | 거래 |
| `categories.jsonl` | 카테고리 |
| `budgets.jsonl` | 월 예산 |
| `app.log` | 실행 로그 |

JSONL은 한 줄에 JSON 객체 하나를 저장하는 형식이다. 각 파일의 한 줄은 아래와 같다.

```
{"id": "TX-000001", "type": "expense", "date": "2024-01-15", "amount": 45000, "category": "food", "memo": "점심", "tags": ["meal"]}
{"name": "food"}
{"month": "2024-01", "amount": 200000}
```

카테고리 파일이 비어 있으면 `food`, `transport`, `rent`, `salary`, `etc`를 만든다.

## CSV 스키마

import와 export는 같은 스키마를 쓴다. 인코딩은 UTF-8이고 첫 줄은 헤더다.

| column | required | 값 |
|---|---|---|
| `date` | Y | YYYY-MM-DD |
| `type` | Y | income / expense |
| `category` | Y | 등록된 카테고리 |
| `amount` | Y | 양수 정수 |
| `memo` | N | 문자열 |
| `tags` | N | 쉼표 구분 문자열 |

쉼표가 있는 값은 큰따옴표로 감싼다.

```
date,type,category,amount,memo,tags
2024-01-15,expense,food,45000,점심,"meal,work"
```

import는 잘못된 행을 건너뛰고 줄 번호와 이유를 출력한다. 가져온 거래에는 새 id를 붙인다. 중복은 검사하지 않으므로 같은 파일을 두 번 가져오면 거래도 두 번 등록된다. export는 저장 폴더 안에 파일을 만들 수 없다.

## 프로젝트 구조

```
budget_app/
├── __init__.py
├── __main__.py
├── cli.py
├── decorators.py
├── models.py
├── service.py
└── storage.py
tests/
├── __init__.py
└── test_budget_app.py
```

`cli.py`는 명령 해석과 입출력, `service.py`는 가계부 규칙, `storage.py`는 파일 입출력, `models.py`는 데이터 구조와 검증을 맡는다. `decorators.py`는 오류 처리와 실행 로그를 맡는다.

## 설계

| 항목 | 선택 | 대안 |
|---|---|---|
| 저장 형식 | JSONL | CSV |
| 목록 조회 | generator + heapq | 전체 정렬 |
| 수정·삭제 | 임시 파일 + rename | 직접 덮어쓰기 |
| update 입력 | 옵션 | 대화형 |
| 빈 카테고리 파일 | 기본값 생성 | add 차단 |
| 사용 중 카테고리 | 삭제 차단 | 대체 카테고리 |

- 저장 형식: 한 줄씩 읽을 수 있고, 숫자와 태그 목록의 타입이 유지된다.
- 목록 조회: 한 줄씩 읽으면서 출력할 건수만 메모리에 둔다.
- 수정·삭제: 쓰는 도중 종료돼도 원본이 남는다.
- update 입력: 바꿀 항목만 한 줄로 지정한다.
- 빈 카테고리 파일: 처음 실행할 때 바로 거래를 추가할 수 있다.
- 사용 중 카테고리: 기존 거래가 바뀌지 않는다.

최신순은 날짜 내림차순이다. 날짜가 같으면 id가 큰 거래를 먼저 출력한다. `search`는 조건에 맞는 거래를 모아 정렬하므로 결과 건수만큼 메모리를 쓴다.
