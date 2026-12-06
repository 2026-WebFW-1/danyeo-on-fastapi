# `POST /auth/login` 로그인

`POST /auth/login`은 이메일과 비밀번호를 받는다. 성공하면 `200 {id, name}`과 세션 쿠키를 돌려준다. 가입할 때 이름을 비워 둔 사람에게는 저장된 이메일의 `@` 앞부분을 표시한다. 로그인 화면이 보관한 복귀 경로와 쿼리는 브라우저에서 처리한다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 로그인 화면
    participant API as 로그인 API
    participant DB as PostgreSQL
    UI->>API: POST /auth/login
    API->>DB: 이메일로 계정 조회
    DB-->>API: 계정 또는 조회 결과 없음
    API->>API: 비밀번호 해시 검증
    alt 계정이 없거나 비밀번호가 다름
        API-->>UI: 401 INVALID_CREDENTIALS
    else 인증 성공
        API->>DB: 이전 쿠키의 세션이 있으면 삭제하고 새 세션 저장
        DB-->>API: 커밋 완료
        API-->>UI: 200 · 사용자 정보와 새 세션 쿠키
        UI->>UI: 로그인 전 복귀 경로 열기
    end
```

등록되지 않은 이메일과 틀린 비밀번호는 모두 `401 INVALID_CREDENTIALS`다. DB 연결이나 세션 쓰기가 실패하면 `503 DATABASE_UNAVAILABLE`을 돌려주고, 기존 세션을 유지한다.

이메일 형식이나 비밀번호 길이가 잘못되면 `422 VALIDATION_FAILED`다. 출처 검사와 서버 오류 형식은 [공통 오류 규칙](../../API.md#에러-본문)을 따른다.

세션 수명은 기본 7일이며 `SESSION_TTL_SECONDS`로 설정한다. 쿠키는 기본적으로 HTTPS에서 전달된다. 평문 HTTP로 개발 프록시를 사용할 때는 `SESSION_COOKIE_SECURE=false`로 실행한다. 토큰 생성과 교체 기준은 [인증 설계](../../stack/auth.md)에 있다.
