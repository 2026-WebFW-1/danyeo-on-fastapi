# 라이브러리 · 기술 선택

고른 것과, 쓸 수 있었지만 안 쓴 것을 함께 적습니다. 자세한 이유는 주제별 문서에 있습니다.

| 할 일 | 고른 것 | 안 쓴 것 | 문서 |
| --- | --- | --- | --- |
| DB 드라이버 | `psycopg[binary]` 3 | `psycopg2`, `asyncpg` | [db](db.md) |
| ORM · 쿼리 빌더 | 쓰지 않음(SQL 문자열) | SQLAlchemy, SQLModel, Piccolo | [db](db.md) |
| 스키마 변경 | 직접 만든 `scripts/migrate.py` | Alembic, yoyo, dbmate, `initdb.d` | [db](db.md) |
| DB 연결 | 요청마다 새 연결 | `psycopg_pool` (쓸 예정) | [db](db.md) |
| 데이터베이스 이미지 | `pgvector/pgvector:pg17` | `postgres:17` + 확장 설치 | [db](db.md) |
| 비밀번호 해시 | `argon2-cffi` (argon2id) | `bcrypt`, `passlib`, `hashlib.scrypt` | [auth](auth.md) |
| 인증 구현 | 직접 | `fastapi-users`, `authlib` | [auth](auth.md) |
| 세션 전달 | `HttpOnly` 쿠키 + DB 세션 | JWT(`pyjwt`), `SessionMiddleware` | [auth](auth.md) |
| 세션 저장소 | Postgres 테이블 | Redis, 서명 쿠키(`itsdangerous`) | [auth](auth.md) |
| 패키지 관리 | uv | `pip` + `venv`, Poetry, PDM | [tooling](tooling.md) |
| 설정 읽기 | `pydantic-settings` | `python-dotenv`, `UV_ENV_FILE` | [tooling](tooling.md) |
| 린트 · 포맷 | Ruff | Black + isort + Flake8, Pylint | [tooling](tooling.md) |
| 테스트 | pytest | `unittest` | [tooling](tooling.md) |
| 테스트 DB | 개발 DB 재사용 | `testcontainers`, `pytest-postgresql` | [tooling](tooling.md) |
| HTTP 테스트 | `TestClient` | `httpx.AsyncClient` | [tooling](tooling.md) |

## 앞으로 정할 것

구현 차례가 오면 그 주제 문서를 만들고 여기에 줄을 더합니다.

| 할 일 | 후보 |
| --- | --- |
| 이미지 리사이즈 | 지금처럼 브라우저에서(`resizePhoto.js`) · 서버에서(`Pillow`, `pyvips`) |
| 이미지 파일 저장 | 서버 디스크(`pathlib`, `aiofiles`) · S3 호환(`boto3` + MinIO) |
| 이미지 응답 | `FileResponse` · `StreamingResponse` · 프록시의 `X-Accel-Redirect` |
| 임베딩 모델 실행 | `transformers` + `torch` · `onnxruntime` · `open_clip` |
| 벡터 검색 | `pgvector`(이미지에 이미 포함) · Qdrant · Milvus |
| 백그라운드 작업 | 작업 테이블 + 폴링 · `arq`(Redis) · Celery · `BackgroundTasks` |
