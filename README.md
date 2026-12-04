# danyeo-on-fastapi

[danyeo-on](https://github.com/2026-WebFW-1/danyeo-on) 프런트가 쓰는 백엔드(인증 · 사진과 보정 · 글 · 사진 파일)를 Supabase([danyeo-on-be](https://github.com/2026-WebFW-1/danyeo-on-be)) 대신 FastAPI + Postgres로 직접 만들고 운영해 보는 저장소입니다. 목표는 둘입니다.

- 프런트가 상태를 맞추기 쉬운 API를 설계하고 구현하기 → [API 설계](docs/API.md)
- 나중에 Supabase로 하기 어려운 것(이미지 임베딩, 비슷한 사진 찾기)을 붙이기

## 구조

| 위치 | 내용 |
| --- | --- |
| `app/` | FastAPI 앱. 기능마다 폴더(`app/health/` …), 설정은 `app/config.py` |
| `migrations/` | 스키마 변경 SQL. 파일 이름순으로 적용 |
| `scripts/migrate.py` | migration 적용 스크립트 |
| `tests/` | pytest |
| `docs/` | 설계 문서 |
| `notes/<이슈번호>/` | 이슈마다 검토한 대안과 정한 이유 |
| `compose.yaml` | 개발용 Postgres(pgvector 포함). FastAPI는 로컬에서 실행 |

## 처음 실행하기

### 1. 준비

- [Docker Desktop](https://www.docker.com/products/docker-desktop/): 켜 둔 상태여야 합니다.
- [uv](https://docs.astral.sh/uv/): `winget install astral-sh.uv`. 설치 뒤 터미널을 새로 엽니다. Python 3.13은 uv가 알아서 받습니다.

### 2. 설정 파일 만들기

```powershell
copy .env.example .env
```

`.env`의 `DATABASE_URL`은 `compose.yaml`의 계정과 맞춰 두었습니다. 바꾸면 두 곳을 같이 바꿉니다. `.env`는 커밋하지 않습니다.

### 3. DB 띄우기

```powershell
docker compose up -d
docker compose ps        # STATUS가 (healthy)면 준비 끝
```

5432 포트가 이미 쓰이고 있으면(PC에 Postgres가 설치된 경우) 실패합니다. 그때는 `compose.yaml`의 `"5432:5432"`를 `"5433:5432"`로, `.env`의 포트도 `5433`으로 바꿉니다.

### 4. 패키지 설치와 migration

```powershell
uv sync
uv run python -m scripts.migrate
```

`migrations/`에서 아직 적용하지 않은 파일만, 파일 하나를 트랜잭션 하나로 묶어 적용하고 `schema_migrations` 테이블에 기록합니다. 몇 번을 실행해도 됩니다. 스키마를 바꿀 때는 이미 있는 파일을 고치지 않고 새 파일을 추가합니다. `scripts`가 `app`을 불러오므로 `python scripts/migrate.py`가 아니라 `-m`으로 실행합니다.

### 5. 서버 실행

```powershell
uv run fastapi dev
```

- http://localhost:8000/docs 에서 API 문서를 보고 직접 호출해 볼 수 있습니다.
- http://localhost:8000/health/ready 가 `{"status":"ok","db":"up"}`이면 DB까지 연결된 것입니다. `503`이면 3번(DB)과 2번(`.env`)을 확인합니다.

### 6. 테스트

```powershell
uv run pytest                  # 전체. 3번의 DB가 떠 있어야 함
uv run pytest -m "not db"      # DB 없이 되는 것만
uv run ruff check . ; uv run ruff format --check .
```

PR을 올리면 CI가 빈 Postgres를 띄워 같은 순서(린트 → 포맷 → migration → pytest)로 돌립니다.

## VS Code

`FastAPI` 프로필에 Python · Pylance · Ruff · FastAPI 확장을 쓰는 걸 기준으로 설정해 두었습니다.

- 인터프리터: `Ctrl+Shift+P` → Python: Select Interpreter → `.venv`
- `F5` → **FastAPI 서버**: 디버거를 붙여 서버 실행(자동 재시작 없음, 고친 뒤 `Ctrl+Shift+F5`)
- `F5` → **현재 파일**: 열려 있는 파일만 실행
- 저장하면 ruff가 포맷과 import 정리를 합니다.

## DB 정리

```powershell
docker compose down        # 컨테이너만 내림. 데이터는 남음
docker compose down -v     # 데이터까지 지움. 다시 띄운 뒤 4번부터
```

## 작업 규칙

브랜치 · 커밋 · PR은 [danyeo-on Git 규칙](https://github.com/2026-WebFW-1/danyeo-on/blob/main/docs/GIT_CONVENTION.md)을 따르고 Squash merge합니다. PR 하나는 400~500줄 안으로 나눕니다. 설계를 정하면 검토한 대안과 이유를 `notes/<이슈번호>/discussion.md`에 남깁니다.
