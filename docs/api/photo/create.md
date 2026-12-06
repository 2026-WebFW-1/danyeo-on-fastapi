# `POST /photos` 사진 저장

선택한 사진의 메타데이터를 한 트랜잭션으로 저장하고, 각 사진에서 이어 올릴 이미지 크기를 알려 준다.

## 호출 흐름

```mermaid
sequenceDiagram
    participant UI as 업로드 화면
    participant API as 사진 라우터
    participant S as PhotoService
    participant R as PhotoRepository
    participant DB as PostgreSQL
    UI->>API: POST /photos · 사진 목록 필수, 업로드 시도 ID 선택
    API->>DB: 세션 계정 조회
    API->>S: 계정 확인 후 사진 저장 요청
    S->>R: 계정 쓰기 잠금 후 후보 조회
    R->>DB: 계정 행 잠금, ID 또는 파일명으로 조회
    DB-->>R: 기존 사진과 업로드된 이미지 크기
    R-->>S: 저장 후보
    S->>S: 입력별 신규·기존·충돌 판정
    S->>R: 신규 사진 저장 및 누락 파일 키 채우기
    R->>DB: 해당 행에 변경 적용
    S-->>API: 입력 순서대로 저장 결과
    API-->>UI: 커밋 후 200 · 항목별 결과
    UI->>UI: 신규·기존 항목의 missingSizes만 이어 올리기
```

## 요청

필수 쿠키 `session`으로 소유자를 정한다. `X-User-Id`와 `X-Upload-Id`는 선택 헤더다. 프런트는 저장을 시작한 계정을 `X-User-Id`로 보내고, 이번 저장을 식별하는 UUID를 `X-Upload-Id`로 보낸다. 응답을 잃으면 첫 요청의 사진 ID와 시도 UUID를 그대로 사용한다.

```json
{"photos":[{"id":"p_a","fileName":"봄.jpg","hasImage":true}]}
```

각 사진은 `id`와 `fileName`이 필요하다. `takenAt`은 시간대 없는 현지 촬영 시각이다. 시차 `offset`과 좌표 `lat`, `lng`는 모르면 생략한다. 좌표를 보낼 때는 두 값이 모두 필요하다. `hasImage`는 이 파일에서 이미지를 만들 수 있는지 나타내며 기본값은 `false`다. 서버가 세션 계정과 사진 ID로 업로드 경로를 정한다.

## 응답과 재시도

성공하면 `200`과 입력 순서대로 결과 배열을 돌려준다.
신규·기존 항목의 `uploadedAt`은 저장된 행의 등록 시각이다. [이미지 업로드](upload.md)에 그대로 전달한다.

| 항목의 `status` | 의미와 화면 동작 |
| --- | --- |
| `created` | 이번 저장에서 만든 사진이다. 같은 시도 UUID와 ID로 다시 보내도 신규 집계에 포함한다. |
| `existing` | 이미 저장한 사진이다. 같은 계정에서 파일 이름과 현지 촬영 시각이 같으면 중복이다. 양쪽 사진의 촬영 시각이 모두 없으면 이름만 비교한다. |
| `conflict` | 같은 ID에 파일 이름·촬영 시각·시차·좌표 중 다른 값이 있다. 기존 행을 보존하고 해당 파일의 이미지 작업은 건너뛴다. |

모든 항목에 `inputId`가 있다. 신규·기존 항목은 저장된 `photoId`와 지금 올릴 수 있는 `missingSizes` 배열(`full`, `thumb`)도 준다. 과거에 중복 행이 여러 개 있으면 같은 ID가 우선이며, 다른 ID로 조회할 때는 가장 먼저 저장한 행을 택한다. 등록 시각이 같으면 ID순이다. 이전에 이미지를 만들지 못해 경로가 비어 있으면 기존 ID에 업로드 경로를 연결한다. 데모·공개 사진의 경로와 최초 등록 시각은 보존한다.

같은 계정의 쓰기는 순서대로 처리한다. 첫 응답이 유실돼도 같은 요청을 다시 보내면 신규 수를 복구하고, 사이에 올린 이미지 크기는 대상에서 빠진다. 시도 UUID를 생략하면 해당 HTTP 요청에서 추가한 행만 신규다.

요청 안의 반복 ID와 잘못된 입력은 전체 `422 VALIDATION_FAILED`다. 세션이 없거나 만료되면 `401 UNAUTHENTICATED`, 다른 출처의 브라우저 요청은 `403 ORIGIN_MISMATCH`, 시작 계정과 세션이 다르면 `409 SESSION_USER_CHANGED`다. DB 연결 또는 읽기 전용 DB의 쓰기 오류는 `503 DATABASE_UNAVAILABLE`, 그 밖의 서버 처리 오류는 `500 INTERNAL_ERROR`다. DB가 쓰기를 거부하면 트랜잭션 전체를 취소한다.
