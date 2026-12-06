# DB

## 지금 쓰는 것

| 할 일 | 고른 것 |
| --- | --- |
| 드라이버 | `psycopg[binary]` 3 |
| ORM | 쓰지 않음. SQL 문자열을 직접 씀 |
| 스키마 변경 | `migrations/*.sql` + `scripts/migrate.py` |
| 연결 | 요청마다 새로 열고 닫음 (`app/db.py`의 `get_connection`) |
| 컨테이너 이미지 | `pgvector/pgvector:pg17` |

`pgvector` 확장이 든 이미지를 처음부터 쓴 것은, 임베딩을 붙일 때 이미지를 바꾸지 않으려는 것입니다.

## 안 쓴 것

### `asyncpg`

`psycopg` 3보다 빠릅니다. 그런데 `%(name)s` 같은 이름 붙인 파라미터를 지원하지 않아서, SQL을 직접 쓰는 이 프로젝트에서는 긴 `insert`의 가독성이 떨어집니다. 동기 `def` 엔드포인트는 FastAPI가 스레드풀에서 돌려 주므로 서버가 멈추지도 않습니다.

### `psycopg2`

`on conflict ... returning`을 쓰는 데 차이는 없지만 구버전이라 새 프로젝트에 둘 이유가 없습니다.

### SQLAlchemy ORM · SQLModel · Piccolo

ORM을 쓰지 않기로 한 것은 이 저장소의 목적이 쿼리를 감추지 않고 보는 것이기 때문입니다. SQLAlchemy Core(ORM 없이 쿼리 빌더만)를 쓰는 중간 안도 있었는데, `pgvector` 연산자와 `on conflict do nothing`을 쓸 때 결국 생성된 SQL을 확인해야 해서 이점이 작았습니다.

사진 저장소는 요청을 인증한 DB 연결과 소유자를 함께 받아 조회와 변경이 같은 계정의 트랜잭션에서 실행되게 합니다. 사진 서비스는 쓰기 전에 계정 행을 잠그고 기존 사진을 조회해 저장·삭제 여부를 정합니다. 라우터는 커밋이 끝난 뒤 성공을 반환해 커밋 실패도 HTTP 오류로 알립니다.

### Alembic

되돌리기(down)와 모델에서 자동 생성이 핵심 이점입니다. 자동 생성은 ORM 모델이 있어야 쓸 수 있어서 이 프로젝트에서는 못 씁니다. 되돌리기가 필요해지면 다시 봅니다.

### `yoyo-migrations` · `dbmate`

하는 일이 `scripts/migrate.py`(30줄)와 같습니다. 의존성이 늘고 적용 기록 테이블 이름 같은 걸 또 익혀야 합니다.

### `docker-entrypoint-initdb.d`에 SQL 두기

설정만으로 되지만 **데이터 볼륨이 비어 있을 때만 실행됩니다.** 두 번째 migration부터 적용되지 않습니다. `compose.yaml`의 `POSTGRES_USER`를 바꿨는데 기존 볼륨에 반영되지 않아 로그인이 실패한 일과 같은 함정입니다.

### `psycopg_pool` (연결 풀)

연결을 맺는 비용이 있어서 실제로는 풀이 맞습니다. 엔드포인트가 헬스 체크뿐이라 미뤘고, 바꿀 때 한 곳만 고치면 되게 `get_connection`을 FastAPI 의존성으로 빼 두었습니다.

## 스키마 설계에서 정한 것

- **촬영 시각과 저장 시각의 타입을 다르게 둡니다.** 저장 시각은 `timestamptz`(UTC 기준)이고, 촬영 시각은 `timestamp`(시간대 없음)입니다. EXIF는 "교토 현지 오후 3시"처럼 현지 시각만 남기고 시간대가 없는 사진도 많아서, 둘을 `timestamptz`로 합치면 "시간대를 모름"을 표현할 수 없습니다.
- **같은 값을 두 번 저장하지 않습니다.** `timeUncertain`은 `utc_offset`이 비어 있을 때만 참이라 칸으로 두지 않고 읽을 때 계산합니다(danyeo-on-be ERD와 같은 판단).
- **제약은 DB에 겁니다.** 코드에서 "있는지 확인하고 저장"하면 동시 요청이 둘 다 저장될 수 있습니다. `unique` 제약은 그걸 막고, API를 거치지 않는 `psql` 쓰기에도 적용됩니다.
- `check` 제약은 값이 NULL이면 통과시킵니다. "반드시 있어야 한다"는 `not null`로 걸어야 합니다.

## 바꾼 것

- **같은 사진 판단 기준** (2026-12-04): 처음에는 danyeo-on-be를 따라 `(owner_id, file_name, taken_at)`으로 했습니다. `nulls not distinct`라서 촬영 시각이 없고 파일명이 같은 다른 사진(`image.jpg` 두 장)이 같은 사진으로 처리되어 한 장이 사라집니다. 파일 내용 해시 `(owner_id, content_hash)`로 바꿨습니다.
