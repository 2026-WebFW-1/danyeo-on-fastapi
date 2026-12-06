# `POST /auth/signup` 공개 가입

`POST /auth/signup`은 이메일과 비밀번호(12~128자), 선택 이름(100자 이하)을 받는다. 이메일 소유 확인 메일은 보내지 않는다. 이름이 비어 있으면 DB에 `NULL`로 저장한다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant Client as 가입 클라이언트
    participant API as 가입 API
    participant DB as PostgreSQL
    Client->>API: POST /auth/signup
    API->>API: 입력과 출처 확인 후 비밀번호 해시 생성
    API->>DB: 이메일로 계정 추가 시도
    alt 처음 가입한 이메일
        DB-->>API: 계정 저장
    else 이미 등록된 이메일
        DB-->>API: 기존 계정 유지
    end
    API-->>Client: 204 · 본문과 세션 쿠키 없음
```

응답을 놓친 사용자가 같은 이메일로 다시 제출할 수 있다. 대소문자만 다른 이메일도 같은 계정이며, 최초 이름과 비밀번호가 유지된다. 계정 유무를 응답으로 드러내지 않도록 두 경우 모두 본문 없는 `204`를 돌려준다. 가입 응답은 세션 쿠키를 발급하지 않는다.

입력 오류는 `422 VALIDATION_FAILED`로 돌려준다. 오류에는 필드와 이유만 담는다. DB에 연결할 수 없거나 쓰기를 거부하면 `503 DATABASE_UNAVAILABLE`을 돌려준다. 계정과 이름은 한 행에 함께 저장되므로 복구 후 같은 요청으로 재시도할 수 있다.

출처 검사와 서버 오류 형식은 [공통 오류 규칙](../../API.md#에러-본문)을 따른다.
