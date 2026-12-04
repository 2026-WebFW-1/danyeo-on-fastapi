# API 설계

이 서버가 danyeo-on-be(Supabase)의 인증 · 데이터 · 사진 파일을 모두 대신합니다. 출발점은 danyeo-on 프런트가 지금 실제로 부르는 것(`src/services/`)이고, Supabase 모양을 그대로 옮기지 않고 리소스별 REST로 다시 나눴습니다.

판단 기준은 하나입니다. **프런트가 들고 있는 서버 데이터의 복사본을, 적은 요청으로 틀리지 않게 맞출 수 있는가.** 아래 규칙은 모두 이 기준에서 나왔습니다.

## 프런트 호출 → 새 엔드포인트

| 지금 (`src/services/`) | 새 API |
| --- | --- |
| `auth.signInWithPassword` · `signOut` · `getSession` | `POST /auth/login` · `POST /auth/logout` · `GET /me` |
| (가입은 데모 계정만 있어서 화면 없음) | `POST /auth/signup` |
| `rpc('my_data')` | `GET /me` · `GET /photos` · `GET /corrections` · `GET /posts` |
| `rpc('save_photos')` | `POST /photos/batch` |
| `photos.delete().in(ids)` | `POST /photos/batch-delete` |
| `storage.upload` · `createSignedUrl` · `list` · `remove` | `PUT` · `GET /photos/{id}/image/{size}` (목록은 `GET /photos`의 `images`, 삭제는 사진과 함께) |
| `rpc('add_correction')` | `PUT /corrections/{id}` |
| `corrections.delete()` | `DELETE /corrections/{id}` |
| `correction_photos.update()` | `POST /corrections/{id}/move-photo` |
| `rpc('save_post')` · `posts.delete()` | `PUT /posts/{id}` · `DELETE /posts/{id}` |
| `photo_notes.select().in(ids)` (100개씩 나눠 요청) | `GET /photo-notes` |
| `journeys` 읽기 · 쓰기 | `GET /journey` · `PUT /journey` |

## 공통 규칙

### 인증: 세션 쿠키

- 로그인하면 서버가 세션을 DB(`sessions`)에 만들고 `HttpOnly` · `SameSite=Lax` 쿠키로 세션 ID를 줍니다. 프런트 JS는 토큰을 만지지 않습니다.
- 로그아웃은 **그 세션 하나만** 지웁니다. 데모 계정을 여러 사람이 같이 써서, 한 사람의 로그아웃이 남을 끊으면 안 됩니다(지금 `signOut({ scope: 'local' })`과 같은 동작).
- 세션이 없거나 만료되면 모든 API가 `401`입니다. 프런트는 `401`을 받으면 로그아웃 상태로 바꿉니다. `onAuthStateChange` 구독은 없어집니다.
- 쿠키 인증이라 이미지도 `<img src="/photos/p_1/image/thumb">`로 바로 받습니다. 서명 URL과 그 만료 처리가 필요 없습니다. 쿠키가 따라가려면 프런트와 서버가 같은 출처여야 합니다(아래 "주소 합치기").
- JWT(access + refresh)는 쓰지 않습니다. 로그아웃한 토큰을 바로 무효로 만들려면 결국 서버에 목록을 둬야 하고, 그러면 세션과 같아집니다.

### 데이터는 항상 로그인한 사람 것만

- 모든 리소스 경로는 세션의 사용자 범위 안에서만 찾습니다. 남의 리소스는 **`404`** 입니다. `403`은 "그 ID가 있다"는 사실을 알려 줍니다.
- 사진 · 보정 · 글 ID는 지금처럼 **프런트가 만듭니다**(`p_c2a066`). 사진을 브라우저에서 먼저 읽고 나중에 올리므로, 서버가 ID를 새로 매기면 보정 · 글이 가리키는 ID가 어긋납니다.
- 그래서 테이블의 키는 `(owner_id, id)`입니다. danyeo-on-be처럼 `id` 하나가 전체에서 유일하면, 다른 사람이 같은 ID를 먼저 쓴 경우 `409`가 나면서 남의 ID가 있다는 걸 알려 주게 됩니다.

### 만들기는 `PUT /{리소스}/{id}`: 다시 보내도 결과가 같다

- ID를 프런트가 정하므로 만들기도 `PUT`입니다. 응답을 못 받았으면 프런트는 **같은 요청을 그대로 다시 보내면** 됩니다.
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

`GET /photos` · `/corrections` · `/posts` · `/photo-notes`는 응답에 `ETag`를 붙입니다. 프런트가 `If-None-Match`로 보내면, 바뀐 게 없을 때 본문 없이 `304`입니다. 화면을 오갈 때마다 다시 받아도 비용이 작아서, 지금 `myPhotosService`처럼 "계정마다 한 번만 읽고 기억"하는 코드가 단순해집니다.

목록에 페이지 나누기는 두지 않습니다. Journey 계산이 사진과 보정 **전부**를 한 번에 쓰기 때문입니다. 한 사람의 사진이 수만 장이 되면 다시 봅니다.

### 에러 본문

```json
{ "code": "PHOTO_NOT_FOUND", "message": "사진을 찾을 수 없어요" }
```

- 프런트 서비스가 이미 쓰는 `{ status, code, message }`에서 `status`는 HTTP 상태로 옮겼습니다.
- `code`는 대문자 스네이크 케이스이고, 화면 분기는 `message`가 아니라 `code`로 합니다.
- 요청 형식 오류는 `422`, `code: "VALIDATION_FAILED"`이고 `errors`에 칸별 이유가 붙습니다.

### 이름

JSON은 camelCase(`takenAt`, `photoIds`)로, 지금 seed JSON · `my_data()`와 같습니다. 시각은 ISO 8601이고, 서버가 정하는 시각(`createdAt` 등)은 시간대가 붙습니다(`2026-12-04T09:31:24Z`). 사진의 `takenAt`만 시간대 없는 현지 시각입니다.

## 인증 · 사용자

| 요청 | 성공 | 실패 |
| --- | --- | --- |
| `POST /auth/signup` `{ email, password, name }` | `201` + 사용자, 로그인 상태로 쿠키 설정 | `409 EMAIL_TAKEN`, `422` |
| `POST /auth/login` `{ email, password }` | `200` + 사용자, 쿠키 설정 | `401 INVALID_CREDENTIALS` (이메일이 없는지 비밀번호가 틀렸는지 구분하지 않음) |
| `POST /auth/logout` | `204`, 이 세션만 지움. 이미 없어도 `204` | |
| `GET /me` | `200` 사용자 | `401` |

```json
{ "id": "6f1c…", "email": "seojin@demo.local", "name": "윤서진", "picture": null, "provider": "demo", "createdAt": "…" }
```

## 사진

### `GET /photos`

촬영 시각 순서이고, 시각 없는 사진은 맨 뒤입니다(지금 `my_data`와 같음).

```json
[{
  "id": "p_c2a066", "fileName": "IMG_0001.JPG", "contentHash": "9f86d0…",
  "takenAt": "2024-03-04T18:38:50", "offset": "+09:00", "timeUncertain": false,
  "lat": 35.0, "lng": 135.7,
  "camera": { "make": "Apple", "model": "iPhone 13", "focal": 5.1, "aperture": 1.6, "shutter": 0.008, "iso": 50 },
  "fileKey": null, "images": { "full": true, "thumb": true },
  "uploadedAt": "2026-12-04T09:31:24Z"
}]
```

- `ownerId`는 빠집니다. 항상 로그인한 사람 것이라 의미가 없습니다. 지금 `myPhotosService`가 하는 "읽는 사이 계정이 바뀌었나" 확인은, 응답을 받을 때의 `GET /me` 사용자와 비교하는 것으로 바뀝니다.
- `images`는 이미지 두 벌이 올라갔는지입니다. 지금은 창을 닫아 못 올린 이미지를 찾으려고 Storage 폴더 목록을 페이지마다 끝까지 받는데(`getUploadedImagePaths`), 그 일을 이 칸이 대신합니다.
- `fileKey`는 데모 · 공용 사진(`demo:…`, `public:…`)에만 남습니다. 직접 올린 사진은 `images`와 아래 이미지 경로로 찾습니다.

### `POST /photos/batch`

```json
{ "photos": [{ "id": "p_c2a066", "contentHash": "9f86d0…", "fileName": "IMG_0001.JPG", "takenAt": "…", "offset": "+09:00", "lat": 35.0, "lng": 135.7, "camera": { … } }] }
```

`200`이고, 사진마다 결과를 요청 순서대로 줍니다.

```json
{ "results": [
  { "id": "p_c2a066", "status": "saved" },
  { "id": "p_d91f00", "status": "duplicate", "existingId": "p_77ab12" },
  { "id": "p_e00001", "status": "conflict" }
] }
```

| 경우 | `status` | 프런트가 할 일 |
| --- | --- | --- |
| 새 사진 | `saved` | 없음 |
| 같은 ID · 같은 내용을 다시 보냄 | `saved` | 없음 (재전송) |
| 이 ID가 다른 내용에 쓰이고 있음 | `conflict` | ID를 새로 만들어 다시 보냄 |
| 같은 내용이 다른 ID로 있음 | `duplicate` + `existingId` | 자기 캐시의 ID를 `existingId`로 바꿈 |

- **같은 사진은 `contentHash`(파일 바이트의 SHA-256)로 판단합니다.** 지금의 `(파일명, 촬영 시각)`은 촬영 시각이 없고 이름이 같은 다른 사진(`image.jpg` 두 장)을 같은 사진으로 보고 건너뜁니다. 프런트가 올리기 전에 `crypto.subtle.digest`로 계산해 보냅니다.
- **판단 순서는 ID 먼저, 내용 다음입니다.** ID가 다른 내용에 쓰이고 있으면, 같은 내용이 다른 ID로 있더라도 `conflict`입니다. 해시만 먼저 보면 이 경우를 `duplicate`로 잘못 알려 줍니다(#1 리뷰).
- 요청 전체를 트랜잭션 하나로 저장합니다. 같은 새 사진들을 반대 순서로 담은 요청 두 개가 동시에 오면 교착 상태가 될 수 있어서, `deadlock_detected`면 트랜잭션 전체를 다시 시도합니다(#1 리뷰). 요청이 멱등이라 다시 돌려도 결과가 같습니다.
- 한 장이라도 형식이 틀리면 요청 전체가 `422`이고 아무것도 저장하지 않습니다. 형식 오류는 프런트 버그라 고칠 대상입니다.
- 한 번에 최대 500장입니다.

### `POST /photos/batch-delete`

`{ "ids": ["p_1", "p_2"] }` → `200 { "deleted": ["p_1"] }`. 없거나 이미 지운 ID는 `deleted`에서 빠지고 오류는 아닙니다. 이미지 파일도 같이 지웁니다. 수백 개를 지우므로 `DELETE`에 ID를 주소로 싣지 않고 본문으로 받습니다.

보정이 가리키던 사진을 지우면 보정은 남고 그 사진 칸만 비거나 빠집니다(지금과 같음).

### `PUT /photos/{id}/image/{size}` · `GET /photos/{id}/image/{size}`

- `size`는 `full`(긴 변 최대 2048px) · `thumb`(최대 400px). 본문은 WebP 바이트 그대로(`Content-Type: image/webp`)이고 최대 5MB입니다.
- `PUT`은 같은 경로에 덮어써서 다시 보내도 결과가 같습니다. `204`. 사진 행이 없으면 `404`입니다. 순서는 지금처럼 **사진 저장(`saved`) → 이미지 올리기**입니다.
- `GET`은 이미지 바이트와 `Cache-Control: private, max-age=31536000, immutable`, `ETag`를 줍니다. 같은 ID의 이미지는 바뀌지 않으니 브라우저가 오래 들고 있어도 됩니다. 아직 안 올렸으면 `404`입니다.
- 파일은 서버 디스크 `storage/<owner_id>/<size>/<id>.webp`에 둡니다. 경로는 서버가 만들고, 요청의 값을 경로에 그대로 쓰지 않습니다.

## 보정

`GET /corrections`는 만든 순서이고, 한 줄 모양은 지금 `Correction`(type마다 칸이 다름)과 같습니다.

### `PUT /corrections/{id}`

```json
{ "type": "exclude", "photoId": "p_c2a066" }
```

| 경우 | 응답 |
| --- | --- |
| 새로 만듦 | `201` + 저장된 보정 |
| 같은 ID · 같은 내용이 있음 | `200` + 저장된 보정 |
| 같은 ID · 다른 내용이 있음 | `409 CORRECTION_ID_CONFLICT` |
| 이미 뺀 사진의 `exclude` | `200` + **있던 보정** (`id`가 요청과 다름) |
| 가리키는 사진이 없거나 남의 것 | `422 PHOTO_NOT_FOUND` |

이미 뺀 사진의 `exclude`는 다른 탭에서 먼저 뺀 경우라 오류가 아닙니다(be #8). 응답의 `id`가 보낸 것과 다르면 프런트는 자기 캐시의 보정 ID를 바꿉니다. 사진의 `duplicate`와 같은 원리입니다.

### `DELETE /corrections/{id}` · `POST /corrections/{id}/move-photo`

- 삭제는 `204`, 없으면 `404`. 프런트는 `404`를 "이미 지워짐"으로 봅니다.
- `move-photo` `{ "from": "p_1", "to": "p_2" }`는 보정이 가리키는 사진 하나를 바꿉니다. 순서와 만든 시각은 그대로입니다. `200` + 바뀐 보정. 이미 `to`를 가리키고 `from`이 없으면 이미 옮긴 것이라 그대로 `200`입니다(다시 보내도 같음). `to`가 없거나 남의 사진이면 `422`.

## 글

`GET /posts`는 날짜 순서입니다. 한 줄은 `{ id, date, title, body, tags, photoIds, version, updatedAt }`.

### `PUT /posts/{id}`

글 전체(`date`, `title`, `body` 10000자 이하, `tags`, `photoIds`)를 통째로 바꿉니다. 만들 때 `If-None-Match: *`, 고칠 때 `If-Match: "<version>"`(공통 규칙). 성공하면 `200`/`201` + 저장된 글과 새 `ETag`. `photoIds`에 없거나 남의 사진이 있으면 `422`.

`DELETE /posts/{id}`는 `204` / `404`.

## 사진별 글

`GET /photo-notes` → 로그인한 사람의 사진에 달린 글 전부 `[{ photoId, title, body, tags }]`. 지금은 사진 ID를 100개씩 나눠 주소에 실어 묻는데(`getPhotoNotes`), 한 사람의 글 수가 많지 않아 전부 한 번에 줍니다. 쓰기 API는 화면이 생기면 추가합니다.

## Journey

Journey는 프런트가 사진과 보정으로 계산한 결과입니다. 서버는 계산하지 않고 보관만 합니다.

- `GET /journey` → `200 { payload, version, basedOn, stale }` + `ETag`. 아직 없으면 `404`.
- `PUT /journey` `{ payload, basedOn }` + `If-Match`(처음이면 `If-None-Match: *`) → `200`/`201`.
- **`stale`:** 계산 결과는 원본이 바뀌면 낡습니다. 서버는 사용자마다 사진 · 보정이 바뀔 때 1씩 오르는 `dataVersion`을 두고, 프런트는 계산에 쓴 값을 `basedOn`으로 같이 저장합니다. `GET` 때 `basedOn < dataVersion`이면 `stale: true`이고, 프런트가 다시 계산합니다. `dataVersion`은 `GET /me`에도 붙습니다.
- 지금 `journeyService`가 계정마다 쓰기를 한 줄로 세워 "최신인지 보고 쓰는" 일을 `If-Match`가 서버에서 대신합니다.

## 정하지 못한 것

- **`place` 보정:** 프런트 타입에는 `place`가 있는데 danyeo-on-be는 아직 받지 않습니다(`corrections` type check에 없음). 프런트 쪽 계획을 확인하고 넣습니다.
- **데모 사진:** 데모 계정 사진은 지금 public 버킷(`demo-assets`)에 있습니다. 이 서버의 정적 파일로 둘지, 데모 계정도 일반 사진처럼 이미지를 올릴지 정해야 합니다.
- **세션 만료 시간과 비밀번호 규칙:** 처음 구현할 때 정합니다.
- **주소 합치기:** 프런트(`localhost:5173`)와 서버(`localhost:8000`)는 포트가 달라 출처가 다릅니다. Vite 개발 서버의 `proxy`로 `/api`를 이 서버에 넘겨 같은 출처로 만들면 CORS 설정이 필요 없고 `<img src>`도 상대 경로로 됩니다. 이 경우 모든 경로 앞에 `/api`가 붙습니다. 배포 구성은 그때 다시 봅니다.
