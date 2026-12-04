# 스키마 바꾸기

도구 선택과 그 이유는 [stack/db.md](../stack/db.md)에 있습니다.

## 절차

1. `migrations/`에 **새 파일**을 만듭니다. 이름은 번호 네 자리 + 설명입니다.
   ```
   migrations/0002_sessions.sql
   ```
2. SQL을 씁니다. `create table`, `alter table` 모두 됩니다.
3. 적용합니다.
   ```powershell
   uv run python -m scripts.migrate
   ```
4. 확인합니다.
   ```powershell
   docker compose exec db psql -U danyeo-on -d danyeo-on -c "\d <테이블>"
   ```

## 규칙

- **이미 적용한 파일은 고치지 않습니다.** 새 파일을 추가합니다. 내 DB에는 반영되지 않고, 다른 사람과 CI의 DB와 달라집니다.
- 되돌리기(down)는 없습니다. 되돌리려면 반대로 하는 새 migration을 추가합니다.
- 파일 하나가 트랜잭션 하나입니다. 중간에서 실패하면 그 파일의 변경과 적용 기록이 함께 취소되므로, 고쳐서 다시 실행하면 됩니다.
- 적용 기록은 `schema_migrations` 테이블에 파일 이름으로 남습니다. 몇 번 실행해도 안 한 파일만 적용됩니다.

## 확인할 것

새 제약을 걸었다면 **실제로 막히는지** 직접 넣어 봅니다. 통과해야 하는 경우와 막혀야 하는 경우를 둘 다 해 봐야 합니다.

```powershell
docker compose exec db psql -U danyeo-on -d danyeo-on -c "insert into ..."
```

실패해야 하는 쪽에서 제약 이름(`uk_...`, `ck_...`)이 에러 메시지에 나오면 의도한 제약에 걸린 것입니다.

## 처음부터 다시

```powershell
docker compose down -v      # 데이터까지 지움
docker compose up -d
uv run python -m scripts.migrate
```

CI가 매번 이 상태에서 돌기 때문에, 로컬에서만 되는 migration은 PR에서 걸립니다.
