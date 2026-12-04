-- 1. 폴더 만들기
-- uv run python -m scripts.migrate
-- uv run python -m scripts.migrate 기대: 아무 출력 없음 

-- 2. 테이블 확인 
docker compose exec db psql -U danyeo-on -d danyeo-on -c "\d photos"
docker compose exec db psql -U danyeo-on -d danyeo-on -c "select * from schema_migrations"

-- 3. 같은 사진 중복 막기 확인 (중복 실행 같은 해시 실패 )
docker compose exec db psql -U danyeo-on -d danyeo-on -c "insert into photos (id, owner_id, content_hash, file_name) values ('p_1', '00000000-0000-0000-0000-000000000001', repeat('a', 64), 'image.jpg')"
-- 중복 실행(같은 해시) 실패 확인
docker compose exec db psql -U danyeo-on -d danyeo-on -c "insert into photos (id, owner_id, content_hash, file_name) values ('p_2', '00000000-0000-0000-0000-000000000001', repeat('a', 64), 'image.jpg')"
-- 파일 명은 동일하나(다른 해시) 성공 확인
docker compose exec db psql -U danyeo-on -d danyeo-on -c "insert into photos (id, owner_id, content_hash, file_name) values ('p_3', '00000000-0000-0000-0000-000000000001', repeat('b', 64), 'image.jpg')"
-- 위도 경도 제약 확인
docker compose exec db psql -U danyeo-on -d danyeo-on -c "insert into photos (id, owner_id, content_hash, file_name, lat) values ('p_4', '00000000-0000-0000-0000-000000000001', repeat('c', 64), 'image.jpg', 37.5665)"

-- 정리 
docker compose exec db psql -U danyeo-on -d danyeo-on -c "delete from photos"