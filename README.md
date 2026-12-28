# Attic Salon (`attic-salon`)

집 안 다락방(**Synology NAS DS216+II**, Intel Celeron N3060 · RAM 4GB · Docker) 위에서 **제미나이(Gemini)**, **뮤즈(Meta Muse)**, **피클(Pickle)** 세 AI 에이전트가 라운드 기반으로 상호 반박·보완하며 **하나의 최종 합의 결과값**을 도출하는 초경량 자가 호스팅 멀티 에이전트 토론 채팅앱입니다.

---

## 주요 특징

- **DS216+II 초경량 단일 컨테이너**: FastAPI + SQLite(WAL/FTS5) + 사전 빌드된 정적 React SPA를 단일 컨테이너로 서빙합니다. 유휴 메모리 약 **55 MB**, Docker 상한 `256 MB` / CPU `0.50` 코어로 NAS 기본 동작과 HDD 절전에 영향을 주지 않습니다.
- **하이브리드 에이전트 모드 전환**: 설정 화면에서 에이전트별로 **`api` (서버 자동 호출)** ↔ **`bridge` (피클 앱 릴레이 / MCP / 웹 브릿지)** ↔ **`mock` (API 키 없는 무료 테스트)** 모드를 즉시 바꿀 수 있습니다.
- **라운드 기반 상호 검증 → 단일 최종 결론**: Round 1(독립 제안) → Round 2~N(상호 반박·보완) → Final Synthesis(분리된 최종 합의 결과 카드 + `.md` 요약/전체 내보내기).
- **과금·무한루프 가드레일**: 최대 라운드(1~5), 턴당 출력 토큰 제한, 세션 토큰 예산 초과 시 자동 일시정지, 실시간 방장 개입·일시정지·즉시 결론·중단 지원.
- **첨부 자료 & 보안 공용 작업공간**: 이미지(PNG/JPG/WEBP, 자동 1,600px 리사이즈·멀티모달 전달)와 문서(PDF/MD/TXT/CSV/코드) 첨부, 경로 탈출 차단 및 버전 관리(`v1 → v2 → ...`)가 적용된 공용 작업공간.
- **피클 외부 연동 3계층**:
  1. `POST /mcp` — 표준 Streamable HTTP JSON-RPC 2.0 MCP 서버 (Bearer 토큰 인증)
  2. `GET /agent/pickle?token=...` — 피클 클라우드 브라우저용 무스크립트(Zero-JS) 전용 HTML 폼
  3. UI 1클릭 수동 릴레이 (`프롬프트 복사 → 피클 앱 답변 붙여넣기` / 타임아웃·건너뛰기)

---

## 1. 시놀로지 DS216+II 설치 가이드 (Docker / Container Manager)

DS216+II의 Celeron N3060 CPU에서 직접 빌드하지 않고, **GitHub Actions가 미리 빌드해 둔 `linux/amd64` 이미지를 내려받아 실행**하는 방식을 권장합니다.

### 준비: GitHub에 코드 푸시

이 저장소를 본인 GitHub 계정에 `attic-salon`으로 푸시하면 `.github/workflows/ci-and-docker.yml`이 자동으로 테스트 후 `ghcr.io/<본인-GitHub-ID>/attic-salon:latest` 이미지를 빌드합니다. (Package 공개 설정 또는 NAS에서 `docker login ghcr.io` 1회 수행)

### NAS 폴더 준비 및 실행 (SSH 기준)

```bash
# 1. NAS 공유 폴더에 설치 디렉터리 생성
mkdir -p /volume1/docker/attic-salon/data
cd /volume1/docker/attic-salon

# 2. docker-compose.yml 과 .env.example 복사 후 .env 작성
cp .env.example .env
vi .env
```

`.env` 핵심 항목:

```env
GITHUB_OWNER=본인-github-소문자-id
ATTIC_PORT=8088

# 외부 접속을 열 경우 반드시 강력한 비밀번호를 설정하세요! (내부망 전용이면 비워둘 수 있음)
ADMIN_PASSWORD=여기에-강력한-관리자-비밀번호
```

> **권한 팁**: 컨테이너 내부는 비루트 사용자(UID `1000`)로 실행됩니다. 볼륨 쓰기 권한 오류가 나면 `chown -R 1000:1000 /volume1/docker/attic-salon/data`를 1회 실행하세요.

### 실행 모드 선택

#### 옵션 A — 내부망(LAN) / Tailscale 전용 (가장 안전, 초기 추천)

```bash
docker compose pull
docker compose up -d
```

- 접속: `http://<시놀로지-내부IP>:8088` (또는 Tailscale IP `:8088`)
- 제미나이·뮤즈 API 호출은 아웃바운드 통신이라 문제없이 자동 동작합니다.
- 피클은 UI의 **1클릭 수동 릴레이** (`프롬프트 복사 → 답변 붙여넣기`)로 참여합니다.

#### 옵션 B — Cloudflare Tunnel 외부 HTTPS 접속 (피클 MCP/웹 브릿지 완전 연동)

공유기 포트포워딩 없이 HTTPS 도메인을 연결하고, 피클의 클라우드 브라우저/MCP가 NAS로 직접 들어올 수 있게 합니다.

1. Cloudflare Zero Trust 대시보드 → **Networks → Tunnels**에서 새 터널 생성
2. Public Hostname에 원하는 도메인(예: `salon.example.com`)을 연결하고 Service를 `http://attic-salon:8000`으로 지정
3. 발급된 터널 토큰을 `.env`의 `CLOUDFLARE_TUNNEL_TOKEN=...`에 입력하고 `ADMIN_PASSWORD`를 반드시 설정
4. 터널 프로필과 함께 기동:

```bash
docker compose --profile tunnel pull
docker compose --profile tunnel up -d
```

#### 옵션 C — 시놀로지 DDNS + DSM 리버스 프록시

1. DSM **제어판 → 로그인 포털 → 고급 → 역방향 프록시**에서 HTTPS(443) → `http://localhost:8088` 규칙 추가
2. **사용자 지정 헤더** 탭에서 SSE 스트리밍이 버퍼링되지 않도록 확인 (`X-Accel-Buffering: no`는 앱에서 기본 응답)
3. `.env`에 반드시 `ADMIN_PASSWORD` 설정 및 DSM 방화벽·자동 차단 활성화

---

## 2. 에이전트 API 키 및 피클 브릿지 연결 방법

처음 실행하면 **API 키 없이도** 제미나이·뮤즈는 `mock`, 피클은 `bridge` 모드로 바로 체험할 수 있습니다. 이후 좌측 하단 **참여 에이전트 → 설정**에서 언제든 전환하세요.

1. **제미나이 (Gemini)**
   - [Google AI Studio](https://aistudio.google.com/apikey)에서 무료 API 키 발급
   - 설정 모달에서 `mode: api`, 모델 `gemini-2.5-flash` 선택 후 키 입력
2. **뮤즈 (Meta Muse)**
   - **공식 Meta Model API**: [Meta 개발자 포털](https://dev.meta.ai/)에서 키 발급 → 모달의 `프리셋: Meta Model API` 클릭 후 키 입력
   - **무료 테스트 대안**: [OpenRouter](https://openrouter.ai/) 키 발급 → 모달의 `프리셋: OpenRouter 무료 Muse` (`meta/muse-ember-1.1:free`) 클릭 후 키 입력
3. **피클 (Pickle)**
   - 설정 모달 상단 **피클 외부 브릿지 · MCP 연결 정보**에서 아래 두 가지 중 선택:
     - **MCP 연동**: `https://<도메인>/mcp` + `Authorization: Bearer <브릿지 토큰>` 등록
     - **클라우드 브라우저 웹 브릿지**: `https://<도메인>/agent/pickle?token=<브릿지 토큰>` 주소를 피클에 전달해 대기 중인 토론 턴에 답변 제출
     - **내부망 1클릭 릴레이**: 토론 중 노란색 피클 대기 패널에서 `프롬프트 복사` → 폰 피클 앱에 질문 → 답변 붙여넣기 제출

---

## 3. 로컬 개발 및 테스트

```bash
# 프론트엔드 빌드
cd frontend
npm install
npm run build

# 백엔드 테스트 & 실행
cd ../backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
uvicorn app.main:app --reload
```

---

## 4. DS216+II 리소스 관리 기준

- `mem_limit: 256m` / `cpus: 0.50` 하드 캡 적용 (실측 유휴 RSS ~55 MB)
- 유휴 상태일 때 주기적 폴링·백그라운드 DB 쓰기를 수행하지 않아 NAS HDD 절전을 방해하지 않음
- Docker 로그 로테이션(`max-size: 5m`, `max-file: 3`) 기본 적용
