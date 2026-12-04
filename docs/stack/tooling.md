# 개발 도구

## 지금 쓰는 것

| 할 일 | 고른 것 |
| --- | --- |
| 패키지 관리 | uv |
| Python | 3.13 고정 (`.python-version`) |
| 설정 읽기 | `pydantic-settings` |
| 린트 · 포맷 | Ruff |
| 테스트 | pytest |
| 테스트 DB | `compose.yaml`의 개발 DB를 재사용 |
| HTTP 테스트 | `fastapi.testclient.TestClient` |
| CI | GitHub Actions |

- **Python 3.13:** PC에는 3.14가 있지만, 임베딩에 쓸 PyTorch 같은 무거운 패키지는 최신 Python용 빌드가 늦게 나오는 경우가 많아 나중에 버전을 내리는 일을 피했습니다.
- **FastAPI는 로컬에서, DB만 컨테이너로** 띄웁니다. 코드를 고치면 바로 다시 로드되고 디버거를 붙이기 쉽습니다. 둘 다 컨테이너로 두면 패키지를 추가할 때마다 이미지를 다시 빌드해야 합니다. FastAPI 컨테이너는 배포 단계에서 추가합니다.

## 안 쓴 것

### `pip` + `venv`, Poetry, PDM

`pip`는 따로 설치할 게 없지만 의존성 고정(lock)을 직접 해야 합니다. uv는 `uv.lock`을 자동으로 관리하고 Python 자체도 받아 줍니다. Poetry · PDM도 lock을 주지만 uv가 더 빠르고 Ruff와 같은 곳에서 만듭니다.

### `python-dotenv`

`.env`를 읽어 주지만 값 검증과 "값이 없으면 시작할 때 실패"가 없어서 결국 직접 써야 합니다. `pydantic-settings`는 FastAPI가 이미 의존하는 Pydantic 위에 있어 새 의존성 부담이 거의 없습니다.

### `UV_ENV_FILE` 환경 변수

코드를 고치지 않고 `uv run`이 `.env`를 읽게 할 수 있습니다. 컴퓨터 전체에 걸면 다른 프로젝트의 `uv run`도 그 폴더의 `.env`를 읽습니다. 앱이 직접 읽으면 터미널 · `F5` · 테스트에서 모두 같게 동작합니다.

### VS Code `envFile`만 쓰기

`F5` 실행에는 되지만 터미널 실행에는 적용되지 않습니다.

### Black + isort + Flake8, Pylint

Ruff 하나가 세 도구를 대신하고 설정이 `pyproject.toml` 한 곳에 모입니다.

### 표준 `unittest`

DB가 필요한 테스트를 가려내는 것(`-m "not db"`)과 fixture를 직접 만들어야 합니다.

### `testcontainers`, `pytest-postgresql`

테스트마다 DB를 띄워 격리가 확실합니다. Windows에서 느리고, CI에서는 GitHub Actions `services:`로 빈 Postgres를 띄우므로 이미 격리됩니다. 로컬에서는 테스트마다 다른 `owner_id`를 쓰고 끝나면 그 사용자 데이터만 지웁니다.

### `httpx.AsyncClient` + ASGITransport

비동기 엔드포인트를 쓰게 되면 바꿉니다. 지금은 `TestClient`가 서버를 띄우지 않고 앱을 직접 호출해서 포트 충돌이 없습니다.

## CI

danyeo-on의 CI는 Lint & Build지만, 번들을 만드는 빌드 단계가 없는 Python 서버라 목적이 다릅니다. "이 브랜치를 빈 환경에 받아도 동작하는가"를 확인합니다.

| 단계 | 잡는 것 |
| --- | --- |
| `uv sync --locked` | `pyproject.toml`과 `uv.lock`이 어긋남 |
| `ruff check` · `ruff format --check` | import 누락, 안 쓰는 변수, 포맷 |
| `python -m scripts.migrate` | **빈 DB에 처음부터 적용하면 실패하는 SQL.** 로컬 DB는 이미 적용된 상태라 못 잡음 |
| `pytest` | 실제 Postgres에서 동작 |

`astral-sh/setup-uv`는 `v10` 같은 주 버전 태그를 두지 않아서 `v10.4.2`로 고정했습니다.
