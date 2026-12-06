# 테스트

도구 선택과 그 이유는 [stack/tooling.md](../stack/tooling.md)에 있습니다.

## 실행

```powershell
uv run pytest                  # 전체. Postgres가 떠 있어야 함
uv run pytest -m "not db"      # DB 없이 되는 것만
uv run pytest -v -k health     # 이름으로 고르기
```

## 쓰는 규칙

- 테스트는 대상 코드와 같은 도메인에 둡니다. `app/photos/` 테스트는 `tests/photos/`에, 그 도메인에서만 쓰는 fixture는 같은 폴더의 `conftest.py`에 둡니다. `scripts/` 테스트는 `tests/scripts/`에 둡니다.
- 본문을 `# given`, `# when`, `# then`으로 나눕니다. 실행과 확인이 한 줄이어도 나눕니다.
- 테스트 하나에 동작 하나만 둡니다. 조건이 여럿이면 테스트를 나눕니다.
- 테스트 데이터는 그 테스트의 `given`에서 만듭니다. 파일 위쪽에 긴 공용 데이터를 두지 않습니다.
- 이름만 보고 무엇을 검증하는지 알 수 있게 씁니다. 한국어 함수 이름을 씁니다.

```python
def test_DB에_닿지_않으면_ready는_503이다(monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", UNREACHABLE_DATABASE_URL)
    client = TestClient(app)

    # when
    response = client.get("/health/ready")

    # then
    assert response.status_code == 503
```

## DB가 필요한 테스트

`@pytest.mark.db`를 붙입니다. 파일 전체가 DB를 쓰면 위쪽에 `pytestmark = pytest.mark.db`를 둡니다.

데이터는 **테스트마다 다른 `owner_id`를 만들어** 쓰고, 끝나면 그 사용자의 행만 지웁니다. 테스트끼리 섞이지 않고, 직접 넣어 둔 데이터도 건드리지 않습니다.

```python
@pytest.fixture
def owner_id():
    owner = str(uuid4())
    yield owner
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from photos where owner_id = %s", (owner,))
```

## 실패하는 경로를 반드시 테스트합니다

`except` 블록 안의 이름과 상수는 **그 블록이 실행될 때** 확인됩니다. 실패를 한 번도 만들지 않으면 오타가 그대로 지나갑니다. 실제로 `psycopg.OperationlError`, `HTTP_503_SERVICE_UNANAILABLE` 두 오타가 DB를 멈춰 보기 전까지 통과했습니다.

DB가 죽은 상황은 `monkeypatch`로 `database_url`을 닿지 않는 주소로 바꿔서 만듭니다. `docker compose stop db` 없이도 재현됩니다.
