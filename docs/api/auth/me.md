# `GET /me` 세션 복원

보호 주소를 새로고침하면 브라우저가 세션 쿠키로 `GET /me`를 호출한다. 유효한 세션이면 로그인 때와 같은 형식의 `200 {id, name}`을 받아 원래 화면을 연다. 조회는 세션 수명을 연장하지 않는다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 보호 화면
    participant API as 세션 복원 API
    participant DB as PostgreSQL
    UI->>API: GET /me
    alt 세션 쿠키 없음
        API-->>UI: 401 · 로그인 화면으로 이동
    else 세션 쿠키 있음
        API->>DB: 만료 전 세션과 사용자 조회
        alt 유효한 세션
            DB-->>API: 사용자 정보
            API-->>UI: 200 · 원래 화면 열기
        else 세션이 없거나 만료됨
            DB-->>API: 조회 결과 없음
            API-->>UI: 401 · 로그인 화면으로 이동
        else DB 연결 실패
            API-->>UI: 503 · 보호 화면을 가리고 재조회 대기
        end
    end
```

쿠키가 없거나 세션을 찾을 수 없거나 만료됐으면 `401 UNAUTHENTICATED`를 받아 로그인 화면으로 이동한다. DB에 연결할 수 없으면 `503 DATABASE_UNAVAILABLE`을 받아 보호 화면을 가린다. 복구 후에는 같은 쿠키로 다시 조회할 수 있다.

서버 오류 본문은 [공통 오류 규칙](../../API.md#에러-본문)을 따른다.
