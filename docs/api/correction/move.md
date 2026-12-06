# `PATCH /corrections/{id}/anchors` 분할·병합 기준 사진 이동

사진 정리 화면은 분할·병합의 기준 사진을 영구 삭제하기 전에 남은 사진으로 기준을 옮긴다. 세션 쿠키와 요청을 시작한 계정의 `X-User-Id`를 보낸다. 경로의 ID는 [보정 목록](list.md)에 나온 실제 보정 ID다.

```json
{"expectedPhotoIds":["a","b"],"fromPhotoId":"b","toPhotoId":"c"}
```

`expectedPhotoIds`는 화면에서 본 기준 사진을 순서대로 담는다. 분할이면 한 장이고, 병합이면 현재 남은 연결을 담는다. 위 요청에서 현재 값이 `[a,b]`이면 두 번째 연결만 바꾼다. 이미 `[a,c]`라면 출발 사진이 삭제됐어도 재시도에 성공한다. 두 경우 모두 본문 없는 `204`다. 생성 시각, 나머지 연결의 순번과 최초 저장 요청에 기록된 사진 ID는 유지된다.

다른 탭이 `[c,b]`로 옮긴 상태라면 같은 도착 사진이 있어도 `409 CORRECTION_ANCHOR_CONFLICT`다. 도착 사진이 이미 다른 자리에 있거나 분할·병합 외 유형이어도 같은 오류다. 내 보정이 없으면 `404 CORRECTION_NOT_FOUND`, 내 도착 사진이 없으면 `404 PHOTO_NOT_FOUND`다.

```mermaid
sequenceDiagram
    participant UI as 사진 정리 화면
    participant API as FastAPI
    participant DB as PostgreSQL
    UI->>API: 사진 삭제 전 PATCH (화면의 기준 순서, 출발, 도착)
    API->>DB: 보정과 도착 사진 확인 후 기준 순서 비교
    alt 화면에서 본 순서 또는 정확한 이동 결과
        API->>DB: 필요한 연결만 갱신하고 커밋
        API-->>UI: 204
        UI->>UI: 모든 이동이 확인되면 사진 삭제 진행
    else 기준 충돌
        API-->>UI: 409
        UI->>API: 사진 삭제를 보류하고 보정 재조회
    end
```

응답을 받지 못했으면 보정 목록을 다시 읽는다. 요청의 결과와 같으면 이동을 반영하고 출발 상태이면 재시도할 수 있다. 제3의 상태이거나 조회까지 실패하면 삭제를 보류한다. 여러 건 중 일부를 되돌릴 때도 확인한 결과 순서를 기대값으로 보내야 다른 탭의 이동을 덮어쓰지 않는다.

세션 만료는 `401`, 출처 불일치는 `403`, 계정 전환은 `409 SESSION_USER_CHANGED`다. 출발과 도착이 같거나 기대 목록에 출발 사진이 없거나 ID가 중복되면 `422`다. DB 연결·쓰기 실패는 `503`, 그 밖의 처리 오류는 `500`이다.
