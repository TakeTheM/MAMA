# MAMA 백엔드

기술 선택·구현 범위 기록: [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md)

API 명세: [OpenAPI 3.1 JSON](docs/openapi.json). 실행 중인 FastAPI 서버의 `/openapi.json` 응답을 저장한 파일입니다. 로컬 서버의 [Swagger UI](http://localhost:8000/docs)에서도 확인할 수 있습니다.

서버 실행 후 `backend/`에서 다음 명령으로 명세를 갱신합니다.

```bash
curl --fail --silent --show-error http://127.0.0.1:8000/openapi.json -o docs/openapi.json
```

현재 백엔드는 SQLAlchemy 동기 Session을 사용하며 **DB 접속 정보는 `DATABASE_URL` 하나로 전달**합니다. PostgreSQL/Supabase는 psycopg를 사용합니다. MySQL은 기존 환경 호환용으로만 지원하며, MySQL 설치나 `MYSQL_*` 환경변수는 필요하지 않습니다.

### 처음 실행

Python 3.13·uv와 접속 가능한 PostgreSQL DB가 필요합니다. `backend/`에서 환경변수를 전달한 뒤 실행합니다. `.env`는 선택 사항이며 프로세스 환경변수가 우선합니다.

```bash
export DATABASE_URL='postgresql://user:password@host:6543/postgres?sslmode=require'

uv sync --locked
uv run alembic upgrade head
uv run fastapi dev main.py --port 8000
```

배포 플랫폼에서는 같은 변수를 환경변수 설정에 등록합니다. 환경변수 변경 후 서버를 재시작하세요. 기존 MySQL 데이터가 PostgreSQL로 자동 이전되지는 않습니다. 마이그레이션은 지정한 DB에 테이블을 생성합니다.

| 환경변수 | 용도 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 접속 URL. `postgresql://`, `postgres://`, `postgresql+psycopg://` 지원 |
| `TEST_DATABASE_URL` | 개발 DB와 다른 전용 테스트 DB. 이름은 `_test`로 끝나야 함 |
| `LLM_API_KEY`, `LLM_MODEL` | 비어 있으면 초안 생성·검수·성과 요약 요청은 `503` 반환 |
| `LLM_BASE_URL` | 기본 `https://api.openai.com/v1` |
| `SUPABASE_URL` | 로그인 확인용 Supabase 프로젝트 주소 `https://<ref>.supabase.co`. 비어 있으면 로그인이 필요한 API는 `503` |

Supabase Transaction pooler에는 `NullPool`과 `prepare_threshold=None`을 적용합니다. URL의 포트·사용자·`sslmode`는 공급자가 제공한 값을 사용하세요. 비밀번호의 URL 예약 문자는 percent encoding이 필요합니다. 기존 MySQL URL `mysql+pymysql://...`도 사용할 수 있습니다.

`GET /api/health`는 서버 상태를, `GET /api/health/db`는 실제 DB 연결을 확인합니다. 캠페인과 상태 이력 스키마를 조회할 수 있으면 `{"db": 1}`이며 연결 또는 스키마 조회에 실패하면 접속 정보를 노출하지 않고 `503`을 반환합니다.

로컬 `.env`가 필요하면 `.env.example`을 `.env`로 복사하고 필요한 값을 채웁니다.

### Vercel 배포

백엔드 프로젝트의 Root Directory를 `backend`로 지정하고 Production의 `DATABASE_URL`에 백엔드가 사용할 PostgreSQL 주소를 설정합니다. 빌드 명령 재정의가 켜져 있다면 해제해 `pyproject.toml`의 빌드 스크립트가 실행되도록 합니다. 프로덕션 빌드는 앱 배포 전에 같은 DB에서 이 백엔드에 필요한 리비전(기본 `0008`, `MIGRATION_TARGET`으로 변경)까지만 `alembic upgrade`를 실행합니다. 스키마를 변경할 수 있는 DB 계정이 필요합니다.

프리뷰 빌드는 DB를 변경하지 않습니다. 프리뷰용 DB는 해당 환경의 `DATABASE_URL`을 지정한 뒤 `backend/`에서 `uv run alembic upgrade head`로 별도로 준비합니다. 이미 배포한 환경에서 `relation "campaigns" does not exist`가 발생하면, 해당 배포와 같은 DB 및 스키마에 마이그레이션을 적용하고 `GET /api/health/db`가 200을 반환하는지 확인합니다.

### 로그인(Supabase Auth)

로그인은 프론트가 Supabase Auth(Google)로 처리하고, 백엔드는 요청의 `Authorization: Bearer <access token>`만 검증합니다. 백엔드에는 Google 키·세션 쿠키·비밀값이 없습니다.

- **서명**: `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`의 비대칭 키(ES256·RS256·EdDSA)로만 검증합니다. Supabase 대시보드 Project Settings → JWT Keys에서 **비대칭 서명 키로 전환해야 합니다**. 예전 HS256 공유 비밀 토큰은 `401`입니다. (HS256이면 프론트 proxy의 `getClaims()`도 매 요청 Supabase를 호출합니다.)
- **클레임**: `iss = {SUPABASE_URL}/auth/v1`, `aud = role = authenticated`, `exp`·`iat`·`sub` 필수, 익명 사용자 거절, `app_metadata`에 Google 로그인 계정만. `user_metadata`는 사용자가 바꿀 수 있어 표시 이름에만 씁니다.
- **응답 코드**: 토큰이 없거나 잘못됨·만료 → `401`(프론트가 로그인 화면으로 보냄). 토큰은 유효하지만 셀러에 연결할 수 없음 → `403`과 한국어 `detail`. JWKS를 받지 못함·`SUPABASE_URL` 없음 → `503`.
- **셀러 연결**: `users.supabase_user_id`(토큰 `sub`)로 찾고, 없으면 첫 요청 때 만듭니다. 같은 이메일의 기존 계정(예전 Google 로그인·이메일 로그인)은 `@gmail.com` 주소일 때만 자동 연결합니다. 그 밖의 주소는 `403`이며, 운영자가 소유권을 확인한 뒤 해당 행의 `supabase_user_id`에 Supabase 사용자 UUID(대시보드 Authentication → Users)를 직접 넣습니다. 동시 첫 요청에서도 한 계정에는 Supabase 사용자가 하나만 연결됩니다.
- **Supabase 대시보드 설정**: Authentication → Providers에서 Google만 켜고 Email 가입은 끕니다(Google 계정이 아닌 토큰은 어차피 `401`). Google Cloud Console의 OAuth 클라이언트 리디렉션 URI는 `https://<ref>.supabase.co/auth/v1/callback`입니다. 프론트 쪽 설정은 `frontend/.env.example`을 따릅니다.

### 배포 순서 (Supabase Auth 전환)

운영 빌드는 기본으로 `0008`까지 적용합니다. `0008`은 소셜 트렌드 스냅샷 테이블을 추가합니다. `0007`은 `users.supabase_user_id`를 추가하고 예전 쿠키 세션 표(`auth_sessions`)를 지웁니다. 프론트는 이미 Bearer 토큰만 보내므로 예전 세션은 쓸 곳이 없습니다.

- DB가 아직 `0006` 전이면 `0006`(캠페인 소유자 NOT NULL)도 함께 적용됩니다. 소유자 없는 캠페인이 남아 있으면 DDL 전에 멈추므로, Vercel 환경변수 `LEGACY_OWNER_EMAIL`에 넘겨받을 셀러의 Google 이메일을 넣고 다시 배포하거나 직접 적용합니다.

```bash
LEGACY_OWNER_EMAIL='owner@gmail.com' uv run alembic upgrade 0007
```

- 배포 전에 백엔드 Vercel 환경변수 `SUPABASE_URL`을 설정합니다. 예전 `GOOGLE_*`·`JWT_SECRET`·`COOKIE_SECURE`는 지워도 됩니다.
- `0007`을 되돌리면 `auth_sessions`는 빈 표로 다시 만들어집니다(예전 세션은 복구되지 않음).

### Google Trends

초안 생성 시 백엔드는 한국 Google Trends 공개 RSS를 조회합니다. Google에 보내는 요청에는 캠페인 정보가 포함되지 않습니다. `trust_env=False`로 환경 변수의 프록시 설정을 사용하지 않고, HTTPS 피드로 직접 요청합니다. 백엔드 인스턴스별로 성공한 목록을 10분간 캐시합니다. 갱신 중인 다른 요청은 바로 기존 방식으로 초안을 생성합니다. 피드 실패나 3초 마감 시에도 초안 생성은 계속됩니다.

상품 정보나 타깃층에 전체 검색어가 나오는 후보를 최대 5개 전달합니다. `GET /{id}/history`의 초안 생성 이력 `snapshot.google_trends_keywords`에서 LLM에 전달한 목록을 확인할 수 있습니다.

### 소셜 트렌드 주기 수집

백엔드 Vercel 프로젝트에 배포하면 하루 한 번 오전 9시(한국 시간) 시간대에 최신 스냅샷을 수집합니다. `CRON_SECRET`을 백엔드 환경에 설정하면 Vercel이 갱신 요청을 인증합니다. 마지막 정상 스냅샷은 일시적인 요청 실패 시 유지하고 36시간이 지난 데이터는 초안에서 제외합니다.

| 소스 | 설정과 수집 범위 |
| --- | --- |
| YouTube | `YOUTUBE_DATA_API_KEY`에 YouTube Data API를 활성화한 키를 설정합니다. 카테고리 필터 없이 한국 `mostPopular` 차트를 조회하고 영상 태그를 차트 순서대로 수집합니다. |
| Instagram | Facebook Login 기반 Instagram 전문 계정의 `INSTAGRAM_GRAPH_USER_ID`, Hashtag Search 권한이 있는 `INSTAGRAM_GRAPH_ACCESS_TOKEN`, 초기 해시태그 목록 `INSTAGRAM_TREND_HASHTAGS`(쉼표 구분, 최대 5개)를 설정합니다. 초기 해시태그의 최근 공개 게시물에서 반복해서 등장한 해시태그를 수집합니다. |
| TikTok | Creative Center에서 수동 확인할 수 있습니다. 상업용 자동 수집에 사용할 공식 해시태그 API 접근 경로가 확인되면 추가합니다. |

각 소스는 해당 자격 증명이 있는 경우에만 호출합니다. 출처별 키워드만 보관하며 게시물 본문, 계정 정보, 동영상 제목은 저장하지 않습니다. 초안은 상품 정보와 전체 단어가 일치하는 소셜 키워드를 최대 5개까지 참고합니다. 초안 생성 이력의 `snapshot.social_trend_keyword_counts`에는 출처별 전달 개수만 기록합니다. 모든 소스가 실패하면 502, 설정된 소스가 없으면 503을 반환합니다.

### 캠페인 API

컬렉션 URL은 **끝 슬래시 없는 `/api/v1/campaigns`**입니다. 모든 호출자가 같은 작업공간의 캠페인을 조회하고 상태에 따라 수정할 수 있습니다. 외부 접근을 제한해야 하는 환경에서는 서비스 앞단에서 접근을 제어합니다. 기존 DB에는 `alembic upgrade head`를 적용합니다. 기존 캠페인과 이력은 보존됩니다.

| 메서드·경로 (기본 경로 뒤에 연결) | 요청·동작 |
| --- | --- |
| `POST` 컬렉션 | `{ "content": "오늘 구운 빵 🍞", "initial_budget_amount": 100000, "initial_budget_days": 7 }`, 201 기획중 생성 |
| `GET` 컬렉션 | 공유 캠페인 목록. `limit=20`(1~100), `offset=0`. 생성 시각·ID 내림차순 |
| `GET /{id}` | 상세·허용 동작·현재 반려 사유 |
| `PATCH /{id}` | 변경할 기획 정보·문구·채널 초안·예산만 전송. 기획중·초안 생성됨·수정 요청에서 가능 |
| `POST /{id}/generate-draft` | 기획중 → 초안 생성됨. 공유 작업공간의 최근 평가 완료 캠페인이 있으면 `reference_campaign_id` 반환 |
| `POST /{id}/request-review` | 본문 생략 또는 `{"drafts":{"instagram":{"caption":"오늘 구운 빵","hashtags":["#빵"]}}}`. 검수 완료 시 승인 가능. 위험 표현은 경고로 반환하며, 수정하려면 같은 경로로 새 문구를 제출 |
| `POST /{id}/approve` | 본문 없음. 검수 대기에서 현재 문구의 검수가 완료된 경우에만 승인됨으로 전환 |
| `POST /{id}/schedule` | `{ "scheduled_at": "2030-01-01T09:00:00+09:00" }`, 승인됨 → 게시 예약됨 |
| `POST /{id}/publish` | 본문 생략 또는 `{ "published_at": "실제 게시 시각 ISO 8601" }`, 게시 예약됨 → 집행중 |
| `POST /{id}/end` | 본문 생략 또는 `{ "ended_at": "실제 종료 시각 ISO 8601" }`, 집행중 → 종료 |
| `POST /{id}/reject` | `{ "reason": "플랫폼에서 표현 수정을 요청했습니다" }`, 게시 예약됨 → 플랫폼 반려 |
| `POST /{id}/request-revision` | 본문 없음. 플랫폼 반려 → 수정 요청 |
| `POST /{id}/cancel` | 기획중·초안 생성됨·게시 예약됨 → 취소. 취소 후 변경 불가 |
| `PUT /{id}/performance` | 종료 상태에서 `impressions`, `clicks`, `conversions`, `ad_spend`, `revenue`를 모두 전달. 서버가 ROAS를 계산하고 요약 생성 |
| `GET /{id}/performance` | 저장한 성과 입력, ROAS, 요약·제안과 처리 상태 조회 |
| `POST /{id}/performance/complete` | 본문 없음. 현재 입력의 요약이 준비되면 성과 평가 완료로 전환 |
| `GET /{id}/history` | 기록 시각·이전/다음 상태·당시 일정과 예산·반려 사유를 시간·ID 오름차순으로 조회 |

정상 흐름은 `생성 → 초안 생성 → 검수 요청 → 승인 → 예약 → 게시 → 종료 → 성과 입력 → 평가 완료`입니다. 플랫폼 반려 후에는 `다시 고치기 → 수정 → 검수 요청 → 승인 → 재예약` 순서로 진행합니다. `publish`와 `end`에 본문을 생략하면 서버 현재 시각을 기록합니다. 예약 시간 예시가 실행 시점보다 과거라면 미래 날짜로 바꿉니다.

- 기존 문자열 전용 캠페인은 `content`로 기획중에서 바로 검수를 요청할 수 있습니다. 채널을 선택한 캠페인은 먼저 초안을 생성하고, `content`는 첫 채널의 캡션을 반영합니다. 이미 승인된 캠페인은 기존 상태에서 계속 진행할 수 있습니다.
- 검수 요청은 `pending`, `failed`, `passed` 상태를 기록합니다. `passed`는 검수가 완료됐다는 뜻입니다. `review.findings`에 경고가 있어도 셀러가 승인할 수 있고, 수정하려면 채널형 캠페인은 `drafts`, 문자열 전용 캠페인은 `content`를 보내 재검수합니다. 원문 위치는 채널별로 캡션과 해시태그를 줄바꿈으로 연결한 문자열의 유니코드 코드 포인트 기준이며, 끝 인덱스는 포함하지 않습니다. 문자열 전용 캠페인의 채널 표시는 `legacy`입니다. 실패 또는 연결 중단 시 본문 없이 같은 경로를 재시도할 수 있습니다.
- 성과 입력은 0 이상 정수이며 광고비가 0이면 `roas`는 `null`입니다. 요약 오류 뒤에도 입력과 ROAS는 조회할 수 있고 같은 `PUT`으로 재시도합니다. 응답 상태가 `ready`일 때 평가를 완료할 수 있습니다.
- 예산은 양수 정수 원, 기간은 양수 정수 일수입니다.
- 예약의 `budget_amount`, `budget_days`는 생략하면 최초 예산·기간을 사용합니다. 과거 예약은 422이며, 현재부터 정확히 24시간을 포함한 24시간 이내는 `warnings`에 안내만 남기고 저장합니다.
- 입력 시각은 시간대가 있는 ISO 8601 문자열이며 응답은 UTC `Z`입니다. 미래 게시·종료와 게시보다 이른 종료는 422입니다. 실제 발생 시각과 사용자가 기록한 서버 시각은 구분합니다.
- 승인 후 광고 수정, 상태 순서 건너뛰기·중복 전이는 409입니다. `allowed_actions`는 서버가 판단합니다. 예약 시간이 지나거나 기간이 끝나도 자동으로 상태를 바꾸지 않습니다.
- 다시 고치기에서는 현재 예약 정보를 비웁니다. 기존 예약·반려 사유는 이력에 보존하고 수정 화면용 `rejection_reason`도 응답합니다. 재예약 기본 예산은 최초 입력값입니다.
- 상태 변경과 이력 저장은 같은 트랜잭션입니다. 동일 캠페인의 변경은 행 잠금으로 직렬화하며, 충돌 시 현재 상태를 기준으로 거절합니다.

### DB 통합 테스트

개발 DB와 다른 전용 PostgreSQL 테스트 DB를 준비하고 URL을 지정합니다. 테스트 계정에는 마이그레이션과 테이블 정리 권한이 필요합니다.

```bash
export TEST_DATABASE_URL='postgresql://user:password@host:5432/mama_test'
uv run pytest
uv run alembic check
```

`alembic check`는 `DATABASE_URL`의 스키마를 확인합니다. 테스트는 `TEST_DATABASE_URL`에 마이그레이션을 적용하고 각 테스트 전후 업무 테이블을 비웁니다. 이름이 `_test`로 끝나지 않거나 개발 DB와 동일한 접속 대상은 거절합니다. 테스트 URL이 없으면 DB 통합 테스트는 건너뜁니다. SQLite로 잠금을 대신하지 않습니다.

기존 MySQL 전용 테스트 환경도 사용할 수 있습니다. `compose.yaml`은 해당 로컬 DB를 선택적으로 띄우는 용도이며 서버 실행의 필수 단계가 아닙니다. 이 경우에만 Compose의 `MYSQL_ROOT_PASSWORD`, `MYSQL_PASSWORD`를 별도로 지정합니다.

의존성을 바꾸면 `uv.lock`과 백엔드 배포용 `requirements.txt`을 함께 갱신합니다.

```bash
uv export --frozen --format requirements-txt --no-hashes --no-emit-project --no-dev -o requirements.txt
```
