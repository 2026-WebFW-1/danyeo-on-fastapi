# `PUT /photos/image/{size}` 이미지 한 크기 저장

브라우저는 [사진 저장](create.md)이 돌려준 `missingSizes`마다 요청을 하나 보낸다. 쿼리에 결과의 `photoId`를 `id`로, 등록 시각을 `uploadedAt`으로 보낸다. ID가 `.`이나 `..`여도 그대로 전달할 수 있다. 쿠키로 로그인하고 `X-User-Id`에 업로드를 시작한 계정의 UUID를 보낸다.

본문은 브라우저가 만든 정지 이미지의 바이트다. `Content-Type`은 `image/webp` 또는 JPEG 대체 인코딩의 `image/jpeg`다. 서버는 지정한 형식으로 디코딩할 수 있는지 확인한다. 긴 변은 `thumb` 400px, `full` 2048px까지다. 파일당 한도는 기존 비공개 `photos` 버킷과 같은 1 MiB(1,048,576바이트)다.

```mermaid
sequenceDiagram
    participant UI as 업로드 화면
    participant API as FastAPI
    participant S as PhotoService
    participant R as PhotoRepository
    participant DB as PostgreSQL
    participant B as photos 버킷
    UI->>API: PUT · 크기, ID, 등록 시각, 바이트
    API->>DB: 세션과 시작 계정 확인
    API->>S: 이미지 검증 후 저장 요청
    S->>R: 등록 시각과 파일 키 조회
    R->>DB: 사진 행 잠금
    S->>B: 계정과 콘텐츠 해시로 만든 키에 쓰기
    S->>R: 성공한 객체 키를 해당 크기에 등록
    R->>DB: 크기별 참조 갱신
    API-->>UI: 커밋 후 204, 본문 없음
```

같은 바이트를 다시 보내면 같은 객체를 가리킨다. 다른 바이트는 별도 키에 쓰고 DB 커밋 이후 새 이미지가 보인다. 버킷이 파일을 썼어도 서버가 버킷의 성공 응답을 받지 못하면 참조를 바꾸지 않는다. DB 등록이 실패할 때도 이전 이미지와 완료 표시가 유지된다.

DB 커밋 후 브라우저가 `204`를 받지 못한 경우에는 이미 해당 크기의 업로드가 끝났다. 같은 사진을 다시 선택하면 사진 저장 응답의 `missingSizes`에서 그 크기가 빠진다.

버킷에는 교체·삭제된 파일이나 DB에 등록하지 못한 파일이 남을 수 있다. 이 API는 참조 없는 객체를 지우지 않는다. 새 파일을 별도로 정리하려면 진행 중인 업로드가 끝난 뒤, 쓰기를 멈춘 상태에서 `{계정 UUID}/content/` 아래의 객체와 같은 계정의 모든 크기가 가리키는 키를 대조한다.

| HTTP | 화면에서 확인할 결과 |
| --- | --- |
| `401 UNAUTHENTICATED`, `403 ORIGIN_MISMATCH`, `409 SESSION_USER_CHANGED` | 로그인 세션, 브라우저 출처 또는 시작 계정이 맞지 않는다. |
| `404 PHOTO_NOT_FOUND`, `412 PHOTO_CHANGED` | 사진이 없거나 같은 ID로 다시 등록됐다. 이전 업로드를 중단한다. |
| `409 PHOTO_NOT_UPLOADABLE` | 현재 행에 이 계정의 업로드 경로가 없다. 공개·데모 사진의 원본을 보호한다. |
| `413 IMAGE_TOO_LARGE`, `415 INVALID_IMAGE`, `422 VALIDATION_FAILED` | 각각 바이트 한도 초과, 허용하지 않는 이미지, 잘못된 ID·크기·등록 시각·헤더다. |
| `503 PHOTO_STORAGE_UNAVAILABLE`, `503 DATABASE_UNAVAILABLE`, `500 INTERNAL_ERROR` | 저장소, DB 또는 서버 처리 실패다. 해당 크기를 성공 건수에 넣지 않는다. |
