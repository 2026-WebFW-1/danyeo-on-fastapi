# API 설계

이 서버는 danyeo-on 프런트의 Supabase 호출(`src/services/`)을 리소스별 REST API로 옮기고 있습니다. 인증, 사진 메타데이터 저장, 이미지 업로드·조회, 보정 저장·조회·해제와 기준 사진 이동을 제공합니다.

판단 기준은 하나입니다. **프런트가 들고 있는 서버 데이터의 복사본을, 적은 요청으로 틀리지 않게 맞출 수 있는가.** 아래 규칙은 모두 이 기준에서 나왔습니다.

## 프런트 호출 → 새 엔드포인트

아래 대응표에는 후속 설계 중인 경로도 포함됩니다. 현재 서버에서 제공하는 API는 [엔드포인트별 문서](#엔드포인트별-문서)에서 확인할 수 있습니다.

| 지금 (`src/services/`) | 새 API |
| --- | --- |
| `auth.signInWithPassword` · `signOut` · `getSession` | `POST /auth/login` · `POST /auth/logout` · `GET /me` |
| 가입 화면 없음. 계정 등록은 API로 호출 | `POST /auth/signup` |
| `rpc('my_data')` | `GET /me` · `GET /photos` · `GET /corrections` · `GET /posts` |
| `rpc('save_photos')` | `POST /photos` |
| 사진 정리에서 한 장 영구 삭제 | [`DELETE /photos?id=…`](api/photo/delete.md) |
| `storage.upload` · `createSignedUrl` · `list` | [이미지 업로드](api/photo/upload.md), [이미지 조회](api/photo/image.md), 목록은 `GET /photos`의 `images` |
| `rpc('add_correction')` | `PUT /corrections/{id}` |
| `corrections.delete()` | `DELETE /corrections/{id}` |
| `correction_photos.update()` | `PATCH /corrections/{id}/anchors` |
| `rpc('save_post')` · `posts.delete()` | `PUT /posts/{id}` · `DELETE /posts/{id}` |
| `photo_notes.select().in(ids)` (100개씩 나눠 요청) | `GET /photo-notes` |
| `journeys` 읽기 · 쓰기 | `GET /journey` · `PUT /journey` |

## 공통 규칙

### 인증: 세션 쿠키

- 로그인하면 서버가 세션을 DB(`sessions`)에 만들고 `HttpOnly` · `SameSite=Lax` 쿠키로 세션 ID를 줍니다. 프런트 JS는 토큰을 만지지 않습니다.
- 로그아웃은 **그 세션 하나만** 지웁니다. 데모 계정을 여러 사람이 같이 써서, 한 사람의 로그아웃이 남을 끊으면 안 됩니다(지금 `signOut({ scope: 'local' })`과 같은 동작).
- 세션이 없거나 만료되면 보호된 API는 `401 UNAUTHENTICATED`를 반환합니다. 가입과 로그인은 세션 없이 호출할 수 있습니다.
- 브라우저는 이미지도 같은 출처에서 세션 쿠키로 요청합니다.
- JWT(access + refresh)는 쓰지 않습니다. 로그아웃한 토큰을 바로 무효로 만들려면 결국 서버에 목록을 둬야 하고, 그러면 세션과 같아집니다.

### 데이터는 항상 로그인한 사람 것만

- 모든 리소스 경로는 세션의 사용자 범위 안에서만 찾습니다. 남의 리소스는 **`404`** 입니다. `403`은 "그 ID가 있다"는 사실을 알려 줍니다.
- 사진 · 보정 · 글 ID는 지금처럼 **프런트가 만듭니다**(`p_c2a066`). 사진을 브라우저에서 먼저 읽고 나중에 올리므로, 서버가 ID를 새로 매기면 보정 · 글이 가리키는 ID가 어긋납니다.
- 그래서 테이블의 키는 `(owner_id, id)`입니다. danyeo-on-be처럼 `id` 하나가 전체에서 유일하면, 다른 사람이 같은 ID를 먼저 쓴 경우 `409`가 나면서 남의 ID가 있다는 걸 알려 주게 됩니다.

### 만들기는 `PUT /{리소스}/{id}`: 다시 보내도 결과가 같다

- 여러 장을 함께 저장하는 사진은 [사진 저장](api/photo/create.md)의 규칙을 따릅니다.
- 단건 리소스는 ID를 프런트가 정하므로 만들기도 `PUT`입니다. 응답을 못 받았으면 프런트는 **같은 요청을 그대로 다시 보내면** 됩니다.
- 같은 ID에 같은 내용이 이미 있으면 `200`과 저장된 리소스, 새로 만들었으면 `201`과 저장된 리소스입니다.
- 같은 ID에 다른 내용이 있으면 `409`입니다(보정은 고칠 수 없는 기록이라서). 글은 고칠 수 있어서 아래 버전 규칙을 따릅니다.

### 쓰기 응답에는 저장된 결과를 담는다

`createdAt` · `updatedAt` · `version`처럼 서버가 정하는 값이 있으니, 쓰기는 저장된 리소스를 돌려줍니다. 프런트는 목록을 다시 받지 않고 그 결과로 캐시를 고칩니다. 지금 `save_post`는 아무것도 돌려주지 않아서, 프런트가 `updatedAt`을 알려면 `my_data`를 다시 불러야 합니다.

### 동시 수정: `version` + `If-Match`

- 고칠 수 있는 리소스(글, Journey)는 정수 `version`을 갖고, 응답 헤더 `ETag: "3"`으로도 줍니다.
- 고칠 때는 `If-Match: "3"`을 보냅니다. 그 사이에 누가 고쳐서 버전이 다르면 `412`와 지금 저장된 리소스를 돌려줍니다. 프런트는 덮어쓸지 다시 불러올지 고릅니다.
- 처음 만들 때는 `If-None-Match: *`를 보냅니다. 이미 있으면 `412`입니다.
- `If-Match` 없이 고치려 하면 `428`입니다. 두 탭에서 고친 글이 조용히 덮어써지는 일(지금 `save_post`)을 막습니다.

### 목록 다시 받기: `ETag` → `304`

[사진 목록](api/photo/list.md)과 [보정 목록](api/correction/list.md)은 응답에 `ETag`를 붙입니다. 프런트가 `If-None-Match`로 보내면 목록이 그대로일 때 본문 없이 `304`를 받습니다. 글, 사진별 글 목록에도 같은 방식을 적용할 계획입니다.

목록에 페이지 나누기는 두지 않습니다. Journey 계산이 사진과 보정 **전부**를 한 번에 쓰기 때문입니다. 한 사람의 사진이 수만 장이 되면 다시 봅니다.

### 에러 본문

```json
{ "code": "PHOTO_NOT_FOUND", "message": "사진을 찾을 수 없어요" }
```

- 프런트 서비스가 이미 쓰는 `{ status, code, message }`에서 `status`는 HTTP 상태로 옮겼습니다.
- `code`는 대문자 스네이크 케이스이고, 화면 분기는 `message`가 아니라 `code`로 합니다.
- 요청 형식 오류는 `422`, `code: "VALIDATION_FAILED"`이고 `errors`에 칸별 이유가 붙습니다.
- 인증과 사진 API는 예상하지 못한 서버 오류에 `500 INTERNAL_ERROR`를 반환합니다. 쓰기 요청에 다른 출처의 `Origin` 헤더가 있으면 `403 ORIGIN_MISMATCH`로 거절합니다.

### 이름

JSON은 camelCase(`takenAt`, `photoIds`)로, 지금 seed JSON · `my_data()`와 같습니다. 시각은 ISO 8601이고, 서버가 정하는 시각(`createdAt` 등)은 시간대가 붙습니다(`2026-12-04T09:31:24Z`). 사진의 `takenAt`만 시간대 없는 현지 시각입니다.

## 엔드포인트별 문서

HTTP 메서드와 경로 한 쌍을 `api/<도메인>/<동작>.md` 한 파일에 적습니다. 화면에서 호출하는 계기, 요청과 응답, 오류 뒤 화면 상태, 설계 이유와 검증 기준을 해당 API 문서에 둡니다.

| 용도 | API |
| --- | --- |
| 공개 가입 | [`POST /auth/signup`](api/auth/signup.md) |
| 로그인 | [`POST /auth/login`](api/auth/login.md) |
| 세션 복원 | [`GET /me`](api/auth/me.md) |
| 로그아웃 | [`POST /auth/logout`](api/auth/logout.md) |
| 내 사진 목록 조회 | [`GET /photos`](api/photo/list.md) |
| 내 보정 목록 조회 | [`GET /corrections`](api/correction/list.md) |
| 내 사진의 보정 저장 | [`PUT /corrections/{id}`](api/correction/save.md) |
| 제외 복구·보정 취소 | [`DELETE /corrections/{id}`](api/correction/delete.md) |
| 분할·병합 기준 사진 이동 | [`PATCH /corrections/{id}/anchors`](api/correction/move.md) |
| 썸네일·크게 보기 | [`GET /photos/image/{size}`](api/photo/image.md) |
| 썸네일·보기용 이미지 업로드 | [`PUT /photos/image/{size}`](api/photo/upload.md) |
| 사진 메타데이터 저장 | [`POST /photos`](api/photo/create.md) |
| 사진 한 장 삭제 | [`DELETE /photos`](api/photo/delete.md) |
| 서버 실행 확인 | [`GET /health/live`](api/health/live.md) |
| DB 연결 준비 확인 | [`GET /health/ready`](api/health/ready.md) |

후속 설계는 보정 쓰기, 글, 사진별 글, Journey 순서로 진행합니다. 구현 과정에서 위 대응표의 제안 경로가 바뀔 수 있습니다.

라이브러리 선택과 안 쓴 이유는 [stack/](stack/README.md)에, 작업 절차는 [guide/](guide/)에 있습니다.

## 정하지 못한 것

- **주소 합치기:** 프런트(`localhost:5173`)와 서버(`localhost:8000`)는 포트가 달라 출처가 다릅니다. Vite 개발 서버의 `proxy`로 `/api`를 이 서버에 넘겨 같은 출처로 만들면 CORS 설정이 필요 없고 `<img src>`도 상대 경로로 됩니다. 이 경우 모든 경로 앞에 `/api`가 붙습니다. 배포 구성은 그때 다시 봅니다.
