# `DELETE /photos` 사진 삭제

제외 목록에서 선택한 사진 한 장을 지운다. [사진 저장](create.md)에서 허용한 ID `.`와 `..`를 브라우저가 경로로 해석하지 않도록 ID는 쿼리로 전달한다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 사진 정리 화면
    participant API as 사진 라우터
    participant S as PhotoService
    participant R as PhotoRepository
    participant DB as PostgreSQL
    UI->>API: DELETE /photos · id 필수, uploadedAt 선택
    API->>DB: 세션 계정 조회
    API->>S: 계정 확인 후 삭제 요청
    S->>R: 계정 잠금 후 대상 등록 시각 조회
    R->>DB: 내 사진 행을 잠그고 등록 시각 읽기
    DB-->>R: 등록 시각 또는 조회 결과 없음
    R-->>S: 조회 결과
    alt 사진이 없음
        S-->>API: 대상 없음
        API-->>UI: 404 PHOTO_NOT_FOUND
    else 등록 시각이 달라짐
        S-->>API: 재등록된 사진 보존
        API-->>UI: 412 PHOTO_CHANGED
    else 등록 시각 생략 또는 일치
        S->>R: 내 사진 ID로 삭제
        R->>DB: 사진 행 삭제 · 업로드 완료 기록 연쇄 삭제
        R-->>S: 한 행 삭제됨
        S-->>API: 삭제 성공
        API-->>UI: 커밋 후 204
    end
```

## 요청

`DELETE /photos?id=p_a&uploadedAt=2026-12-06T03:00:00Z`

| 위치 | 이름 | 의미 |
| --- | --- | --- |
| 쿼리 | `id` | 필수. 비어 있지 않은 사진 ID를 정확히 하나 보낸다. |
| 쿼리 | `uploadedAt` | 선택. [사진 목록](list.md)에서 읽은 등록 시각을 시간대와 함께 보낸다. 같은 ID가 다시 등록돼 시각이 바뀌었으면 새 사진을 보존한다. 생략하면 처리 시점에 그 ID를 가진 사진이 대상이다. |
| 쿠키 | `session` | 서버가 이 세션의 계정에 속한 사진만 찾는다. |
| 헤더 | `X-User-Id` | 선택. 화면은 삭제를 시작한 계정의 UUID를 보내고 서버는 세션 계정과 대조한다. |

## 응답과 복구

| HTTP 응답 | 의미 |
| --- | --- |
| `204` | 사진 행과 원본·썸네일의 업로드 완료 기록을 한 트랜잭션에서 지웠다. 본문은 없다. |
| `401 UNAUTHENTICATED` / `403 ORIGIN_MISMATCH` | 각각 세션이 없거나 만료된 경우와 브라우저 요청의 출처가 다른 경우다. |
| `404 PHOTO_NOT_FOUND` | 내 목록에 대상이 없다. 이미 지운 사진과 다른 계정의 사진 모두 같은 응답이다. |
| `409 SESSION_USER_CHANGED` | 요청을 시작한 계정과 세션 계정이 다르다. |
| `409 PHOTO_DELETE_REJECTED` | 사진을 확인했지만 DB가 해당 행을 지우지 않았다. |
| `412 PHOTO_CHANGED` | 같은 ID의 등록 시각이 요청과 다르다. 현재 사진을 보존했다. |
| `422 VALIDATION_FAILED` | ID가 없거나 비어 있거나 여러 개다. 등록 시각과 계정 ID의 형식 오류도 여기에 해당한다. |
| `503 PHOTO_DELETE_REJECTED` | 읽기 전용 DB가 삭제를 거부해 트랜잭션이 취소됐다. |
| `503 DATABASE_UNAVAILABLE` / `500 INTERNAL_ERROR` | DB 연결 또는 서버 처리에 문제가 생겼다. 화면은 삭제 결과를 다시 확인한다. |

응답을 잃거나 일반 서버 오류를 받으면 같은 계정의 사진 목록과 보정을 다시 읽는다. 대상이 이미 없으면 남은 제외 보정만 정리한다. 아직 사진이 보이면 첫 삭제가 처리 중일 수 있으므로 기준 사진 복원을 보류한다. 재등록된 사진에는 이전 삭제를 재시도하지 않는다.

실물 이미지 파일 삭제와 보정 변경은 이 API의 트랜잭션에 포함되지 않는다. 파일의 접근 차단과 다른 탭이 사진 재조회와 보정 복원 사이에 같은 사진을 지우는 경우는 별도 검증이 필요하다.
