# `POST /auth/logout` 로그아웃

`POST /auth/logout`은 본문 없이 쿠키에 해당하는 세션 하나를 종료한다. 같은 계정으로 로그인한 다른 기기는 계속 사용할 수 있다. 쿠키가 없거나 세션이 이미 종료·만료된 경우에도 본문 없는 `204`를 반환한다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 브라우저
    participant API as 로그아웃 API
    participant DB as PostgreSQL
    UI->>API: POST /auth/logout · 시작 계정 ID는 선택
    alt 세션 쿠키 없음
        API-->>UI: 204
    else 세션 쿠키 있음
        API->>DB: 쿠키로 유효한 세션 조회
        DB-->>API: 세션 계정 또는 조회 결과 없음
        alt 이미 종료되거나 만료됨
            API-->>UI: 204
        else 시작 계정과 다름
            API-->>UI: 409 SESSION_USER_CHANGED
        else 시작 계정 ID 생략 또는 일치
            API->>DB: 해당 세션 하나 폐기
            DB-->>API: 커밋 완료
            API-->>UI: 204
        end
    end
```

로그아웃 응답이 다른 탭의 로그인보다 늦게 도착할 수 있어 `Set-Cookie`를 보내지 않는다. 브라우저에 남은 쿠키는 DB에서 세션을 폐기한 순간부터 사용할 수 없고 다음 로그인에서 교체된다.

프런트는 로그아웃을 누른 시점의 계정 ID를 `X-User-Id`에 담는다. 재시도 때도 원래 ID를 보내야 한다. 쿠키가 다른 계정으로 바뀌었으면 `409 SESSION_USER_CHANGED`를 반환하고 새 세션을 유지한다. 헤더 없는 요청은 **요청 시점의 쿠키**에 적용되므로 자동 재전송하면 안 된다. 계정 ID만으로는 같은 계정에 다시 로그인해 얻은 새 세션까지 구별할 수 없다.

응답을 놓치거나 `503 DATABASE_UNAVAILABLE`을 받으면 보호 화면을 가리고 [세션 복원 API](me.md)로 현재 계정을 확인한다. 읽기 전용 DB에서 폐기가 실패하면 원래 세션은 유효하므로, 복구 후 사용자가 확인한 계정으로 다시 로그아웃한다.

`X-User-Id`가 UUID 형식이 아니면 `422 VALIDATION_FAILED`다. 출처 검사와 서버 오류 형식은 [공통 오류 규칙](../../API.md#에러-본문)을 따른다.
