# danyeo-on-fastapi

[danyeo-on](https://github.com/2026-WebFW-1/danyeo-on)의 사진 기능을 FastAPI + Postgres로 따로 만들어 보는 저장소입니다. 서비스 백엔드는 [danyeo-on-be](https://github.com/2026-WebFW-1/danyeo-on-be)(Supabase)가 맡고, 여기서는 Supabase로 하기 어려운 것(이미지 임베딩, 비슷한 사진 찾기)과 상태 관리하기 좋은 API 모양을 시험합니다.

## 실행

Docker Desktop, [uv](https://docs.astral.sh/uv/)가 필요합니다.

```powershell
copy .env.example .env
docker compose up -d     # Postgres(pgvector 포함)
uv sync
uv run python -m scripts.migrate
uv run fastapi dev       # http://localhost:8000/docs
```

- `uv run python -m scripts.migrate`: `migrations/`의 SQL 파일을 이름순으로, 아직 적용하지 않은 것만 파일 하나당 트랜잭션 하나로 적용합니다. 적용 기록은 `schema_migrations` 테이블에 남습니다. 이미 적용한 파일은 고치지 않고 새 파일을 추가합니다.
- `uv run pytest`: `db` 표시가 붙은 테스트는 위 Postgres가 떠 있어야 합니다. DB 없이 돌리려면 `uv run pytest -m "not db"`.

## 정한 것과 이유

- **DB만 컨테이너로 띄우고 FastAPI는 로컬에서 실행한다.** 코드를 고치면 바로 다시 로드되고 디버거를 붙이기 쉽습니다. FastAPI 컨테이너는 배포 단계에서 추가합니다.
- **ORM 없이 SQL을 직접 쓴다** (`psycopg` 3). 멱등 저장(`on conflict`)과 `pgvector` 쿼리가 코드에 그대로 보이게 하려는 것입니다.
- **Python은 3.13으로 고정한다.** PyTorch 같은 무거운 패키지는 최신 Python용 빌드가 늦게 나오는 경우가 많습니다.
- **같은 사진은 파일 내용 해시 `(owner_id, content_hash)`로 판단한다.** danyeo-on-be의 `(owner_id, file_name, taken_at)` + `nulls not distinct`는 촬영 시각이 없고 파일명이 같은 다른 사진(`image.jpg` 두 장)을 같은 사진으로 보고 건너뜁니다.
- **`docker-entrypoint-initdb.d`로 스키마를 넣지 않는다.** 볼륨이 비어 있을 때만 실행되어 두 번째 migration부터 적용되지 않습니다.

브랜치 · 커밋 · PR 규칙은 [danyeo-on Git 규칙](https://github.com/2026-WebFW-1/danyeo-on/blob/main/docs/GIT_CONVENTION.md)을 따릅니다.
