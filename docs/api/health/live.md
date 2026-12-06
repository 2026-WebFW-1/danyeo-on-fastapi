# `GET /health/live` 서버 실행 확인

서버 프로세스가 HTTP 요청에 응답하는지 확인한다. 인증과 요청 본문은 필요 없다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant Probe as 상태 점검 클라이언트
    participant API as FastAPI
    Probe->>API: GET /health/live
    API-->>Probe: 200 · status=ok
```

정상 응답은 `200 {"status":"ok"}`다. 이 호출은 DB에 접근하지 않으므로 PostgreSQL이 중단돼도 서버가 응답하면 `200`이다. DB를 사용하는 요청까지 받을 준비가 됐는지는 [준비 상태](ready.md)에서 확인한다.
