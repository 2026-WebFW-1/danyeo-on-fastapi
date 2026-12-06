# `GET /corrections` 내 보정 목록

사진 정리에서 저장한 여행을 보여 주더라도 보정 목록을 읽기 전에는 편집을 열 수 없다. 이미 제외한 사진이나 병합한 여행에 같은 보정을 다시 저장할 수 있기 때문이다.

```mermaid
sequenceDiagram
    participant UI as 사진 정리
    participant API as 보정 라우터
    participant S as 보정 서비스
    participant R as 보정 저장소
    participant DB as PostgreSQL
    UI->>API: GET /corrections (세션 쿠키, 선택 헤더)
    break 쿠키 없음
        API-->>UI: 401
    end
    API->>DB: 세션의 계정 조회
    DB-->>API: 유효한 세션 계정 또는 조회 결과 없음
    break 세션 무효·만료 또는 X-User-Id 불일치
        API-->>UI: 401 또는 409
    end
    API->>S: 계정의 보정 목록 요청
    S->>R: 적용 순서대로 조회
    R->>DB: 내 보정과 대상 사진 ID를 한 문장으로 조회
    DB-->>R: 생성 시각·보정 ID순 행, seq순 사진 ID
    R-->>S: 조회 행
    S-->>API: 유형별 필드를 담은 목록
    API->>API: 계정과 응답 본문으로 ETag 계산
    alt If-None-Match 일치
        API-->>UI: 304 (본문 없음)
    else 첫 조회 또는 목록 변경
        API-->>UI: 200 (보정 배열)
    end
```

## 응답을 적용하는 순서

요청 본문과 쿼리는 없다. 서버는 `session` 쿠키로 계정을 정한다. 프런트는 요청을 시작한 계정의 UUID를 `X-User-Id`로 보낼 수 있다. 보정에는 공통으로 `id`, `type`, `createdAt`이 들어간다. `id`는 보정을 되돌릴 때, 시간대가 있는 `createdAt`은 병합 당시의 사진을 판별할 때 사용한다. 화면은 보정마다 소유자를 읽지 않으므로 `ownerId`는 생략했다.

| 유형 | 추가 필드 | 사용처 |
| --- | --- | --- |
| `rename` | `anchorPhotoId`, `name` | 기준 사진이 속한 여행의 이름 |
| `exclude` | `photoId` | 여행에서 제외할 사진 |
| `mode` | `fromPhotoId`, `mode` | 출발 사진이 속한 구간의 이동 수단. `flight`, `train`, `car` 중 하나 |
| `split` | `beforePhotoId` | 여행을 나누는 경계 바로 뒤의 사진 |
| `transit`, `merge`, `home`, `place` | `photoIds` | 각각 경유 사진들, 병합할 두 여행의 기준 사진, 집으로 지정한 사진, 지점에 넣을 사진들과 맨 마지막 기준 사진 |

보정은 `created_at, id` 오름차순으로 적용한다. 시각이 같은 보정도 재조회 때 같은 자리를 유지한다. 대상 사진은 `correction_photos.seq` 오름차순이다. 이 순서와 필드 이름은 기존 [my_data SQL](https://github.com/2026-WebFW-1/danyeo-on-be/blob/1b68c9abc4bbec227fe1c4c286599c3e6c16aaef/supabase/migrations/20261029000006_rpc.sql#L55-L76)을 따른다.

사진을 영구 삭제하면 그 사진과의 연결만 지운다. 단일 대상은 `null`, 배열은 남은 ID만 반환한다. 모두 지워졌으면 `[]`다. 과거 보정 자체를 빼면 가장 최근의 집이나 지점 지정이 사라져 앞선 지정이 다시 적용될 수 있다. `place`의 기준 사진이 지워져 위치 없는 사진만 남으면 화면은 지점 지정을 해제한다.

계정별 적용 순서에는 `corrections(owner_id, created_at, id)` 인덱스가 있다. 각 보정의 사진 순서는 `correction_photos(owner_id, correction_id, seq)` 기본 키와 같다. `(owner_id, photo_id)` 인덱스는 사진을 삭제할 때 지울 연결을 찾는 데 쓴다.

## 재조회와 오류

`200 []`는 보정이 없다는 뜻이며 편집을 열 수 있다. 같은 계정의 목록을 보관한 경우에만 `If-None-Match`에 이전 `ETag`를 넣는다. `304`면 이전 목록을 유지한다. 세션 계정을 검증값에 포함하므로 두 계정의 빈 목록도 구별된다. 응답을 기다리는 중 계정이 바뀌면 화면은 이전 요청의 성공과 실패를 모두 버린다.

| 응답 | 사진 정리에서 할 일 |
| --- | --- |
| `401 UNAUTHENTICATED` · `409 SESSION_USER_CHANGED` | 이전 계정의 목록을 버리고 현재 로그인 상태를 확인한다. |
| `422 VALIDATION_FAILED` | `X-User-Id`의 UUID 형식을 확인한다. |
| `503 DATABASE_UNAVAILABLE` · `500 INTERNAL_ERROR` · 응답 유실 | 기존 여행은 표시한다. 편집을 막고 재조회에 성공한 뒤 다시 연다. |
