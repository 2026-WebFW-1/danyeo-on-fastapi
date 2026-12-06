# `GET /photos/image/{size}` 썸네일과 크게 보기

사진 격자는 `thumb`, 크게 보기는 `full`을 요청한다. 성공하면 브라우저가 `200` 응답의 이미지 바이트를 그린다. 업로드할 때 JPEG도 `.webp` 이름으로 저장할 수 있어 서버는 바이트 앞부분의 형식 표식으로 `image/jpeg`와 `image/webp`를 구분한다.

```mermaid
sequenceDiagram
    participant UI as 사진 화면
    participant API as FastAPI
    participant S as PhotoService
    participant R as PhotoRepository
    participant DB as PostgreSQL
    participant B as photos 버킷
    UI->>API: 크기, 사진 ID, 기대 계정, 세션 쿠키
    API->>DB: 세션 계정 확인
    API->>S: 요청한 크기의 객체 키 조회
    S->>R: 현재 계정의 사진 ID와 크기 확인
    R->>DB: 이미지 등록 조회
    R-->>S: 등록 여부
    S-->>API: 객체 키 또는 없음
    alt 등록 있음
        API->>B: 해당 객체 읽기
        B-->>API: 바이트 또는 객체 없음
    end
    API-->>UI: 200 이미지 또는 오류
```

필수 쿼리 `id`에 사진 ID를 넣는다. 브라우저는 경로에 있는 `.`와 `..`를 정리하므로 기존 사진 ID를 보존하기 위해 쿼리를 쓴다. 예를 들어 `/photos/image/thumb?id=..`는 ID가 `..`인 썸네일을 요청한다. 선택 쿼리 `owner`는 화면에서 요청을 시작한 계정의 UUID다. 읽을 계정은 쿠키로 정한다.

통합 프런트는 계정별 URL을 쓰고 사진을 다시 열 때 새 표시 식별자(`view`)를 붙인다. 서버는 이 값을 조회 조건으로 쓰지 않는다. 같은 문서에서 Chromium이 이미 그린 이미지를 재사용할 수 있어, 새로 열 때 교체된 파일을 요청하게 했다. 서버는 이미지와 누락 응답에 `Cache-Control: private, no-store`를 보낸다.

## 기존 이미지 연결

서버의 `.env`에 `PHOTO_S3_ENDPOINT`로 기존 비공개 `photos` 버킷의 S3 호환 엔드포인트를 지정한다. 리전과 읽기 자격 증명은 boto3가 서버 프로세스 환경에서 읽는다. 서버를 실행할 셸에 `AWS_DEFAULT_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`를 설정한다. [Supabase S3 설정](https://supabase.com/docs/guides/storage/s3/authentication)

계정·사진 ID·크기 등록에 저장된 객체 키를 읽는다. 키가 비어 있는 과거 등록은 `{계정 UUID}/{size}/{사진 ID}.webp`를 읽는다. 등록과 객체가 모두 있어야 표시한다. 기존 공개 사진(`public:`)과 데모 사진(`demo:`)은 프런트가 원래 키로 주소와 출처를 찾는다. [이미지 업로드](upload.md)

## 오류와 복구

| 응답 | 화면에서 확인할 동작 |
| --- | --- |
| `404 PHOTO_IMAGE_NOT_FOUND` | 요청한 크기의 등록 또는 객체가 없다. 그 자리만 회색으로 표시하고 다른 크기는 계속 사용할 수 있다. |
| `401 UNAUTHENTICATED`, `409 SESSION_USER_CHANGED` | 세션이 없거나 기대 계정과 다르다. 계정 전환은 프런트의 세션 구독이 처리한다. |
| `422 VALIDATION_FAILED` | ID가 없거나 잘못된 크기 또는 계정 형식이다. |
| `503 DATABASE_UNAVAILABLE`, `503 PHOTO_STORAGE_UNAVAILABLE` | 계정을 확인할 수 없거나 저장소에 접근할 수 없다. 복구 뒤 다시 열면 재조회한다. |
| `500 INTERNAL_ERROR`, 이미지 디코딩·네트워크 실패 | 해당 이미지 자리에 대체 표시한다. 크게 보기의 캡션, 닫기, 다음 사진 이동은 그대로 사용할 수 있다. |
