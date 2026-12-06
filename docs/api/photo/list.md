# `GET /photos` 내 사진 목록

챕터는 지점의 사진 ID를 목록과 연결하고, 사진 정리는 위치와 촬영 시각을 기준으로 분류한다. Journey가 전체 사진을 계산에 사용하므로 한 계정의 전체 목록을 반환한다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 사진 화면
    participant API as 사진 라우터
    participant S as PhotoService
    participant R as PhotoRepository
    participant DB as PostgreSQL
    UI->>API: GET /photos · 재조회면 If-None-Match 전달
    API->>DB: 세션 계정 조회
    API->>S: 계정 확인 후 목록 요청
    S->>R: 내 사진 목록 조회
    R->>DB: 사진과 이미지 업로드 여부 조회
    DB-->>R: 촬영 시각순 결과
    R-->>S: 사진 목록
    S-->>API: 소유자와 사진 목록
    API->>API: 소유자와 응답 본문으로 ETag 계산
    alt 요청의 검증값 일치
        API-->>UI: 304 · 캐시한 목록 재사용
    else 첫 조회 또는 목록 변경
        API-->>UI: 200 · 받은 목록으로 갱신
    end
```

## 요청

필수 쿠키 `session`으로 소유자를 정한다. `X-User-Id`는 선택 헤더다. 프런트는 조회 도중 계정이 바뀌는 경우를 구별하려고 읽기를 시작한 계정의 ID를 보낸다. 서버는 이 값과 쿠키의 계정이 다르면 `409 SESSION_USER_CHANGED`를 반환한다. 빈 목록에도 이 검사를 적용한다.

## 응답과 재조회

`200` 응답은 사진 배열이다. 사진이 없는 계정은 `[]`를 받는다.

| 응답 필드 | 사용처 |
| --- | --- |
| `id`, `ownerId` | 지점의 사진과 연결하고 응답의 소유자를 확인한다. |
| `fileName`, `fileKey` | 파일 이름을 표시하고 데모·공개·업로드 사진의 표시 경로를 고른다. |
| `takenAt`, `offset`, `lat`, `lng` | 현지 촬영 시각과 시차, 좌표로 여행을 묶는다. 알 수 없는 값은 `null`이다. |
| `uploadedAt` | 서버의 등록 시각으로 보정 이후에 추가한 사진을 구분한다. [삭제 요청](delete.md)에서도 같은 ID가 다시 등록됐는지 확인할 때 쓴다. |
| `images.full`, `images.thumb` | 원본·썸네일의 업로드 완료 여부를 각각 알려 준다. [이어 올리기](create.md)에 사용한다. |

목록은 촬영 시각순이며 시각이 없는 사진은 마지막에 둔다. 시각이 같은 사진은 ID순이다. 카메라 기종과 촬영 시각 추정 여부는 현재 목록을 받은 뒤에 읽는 곳이 없어 응답에서 제외했다.

`ETag`는 계정과 응답 본문으로 만든 목록 검증값이다. 같은 계정의 성공 응답과 `ETag`가 있을 때만 `If-None-Match` 헤더에 그 값을 넣어 재조회한다. 목록이 그대로면 서버는 본문 없는 `304`를 반환하고 화면은 이전 배열을 재사용한다. 세션이 없거나 만료되면 `401 UNAUTHENTICATED`가 우선한다.

`X-User-Id`가 UUID 형식이 아니면 `422 VALIDATION_FAILED`, DB 연결 오류는 `503 DATABASE_UNAVAILABLE`, 그 밖의 서버 처리 오류는 `500 INTERNAL_ERROR`다. 처음 조회에 실패하면 챕터와 사진 정리에서 다시 시도할 수 있다. 같은 계정에서 응답 유실이나 서버 장애로 갱신에 실패하면 마지막 성공 목록과 실패 안내를 함께 표시한다. 빈 목록도 성공으로 간주한다. 로그아웃하거나 계정이 바뀌면 이전 목록을 버린다.
