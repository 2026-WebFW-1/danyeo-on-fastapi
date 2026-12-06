# `GET /health/ready` DB 연결 준비 확인

서버가 PostgreSQL에 연결해 `SELECT 1`을 실행할 수 있는지 확인한다. 인증과 요청 본문은 필요 없다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant Probe as 상태 점검 클라이언트
    participant API as FastAPI
    participant DB as PostgreSQL
    Probe->>API: GET /health/ready
    API->>DB: 연결 후 SELECT 1 시도
    alt 조회 성공
        DB-->>API: 조회 결과
        API-->>Probe: 200 · status=ok, db=up
    else 연결 또는 조회 중 연결 오류
        API-->>Probe: 503 · status=unavailable, db=down
    end
```

| HTTP | 응답 본문 | 의미 |
| --- | --- | --- |
| `200` | `{"status":"ok","db":"up"}` | DB 연결과 조회에 성공했다. |
| `503` | `{"status":"unavailable","db":"down"}` | DB 연결 또는 조회 중 연결 오류가 발생했다. |
