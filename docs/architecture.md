# 구조와 실행 흐름

## 한 번 실행(`python -m cau_assistant run`)할 때 일어나는 일

```
cli.cmd_run
 ├─ browser.CauSession (Playwright + Edge, data/auth_state.json 쿠키 재사용)
 │   ├─ ensure_eadvisor()  쿠키로 /main/main.do 요청 → loginForm으로 튕기면 창을 띄워 사용자 로그인 대기
 │   ├─ collect.collect_eadvisor()  학습일정·학사일정·과목별 출결
 │   ├─ collect.collect_notices()   eNotice 분류별 + 소프트웨어학부 + 예술공학부 (e-Advisor 실패와 분리)
 │   ├─ ensure_rainbow()   레인보우 목록 접근 확인 → 안 되면 통합 로그인 시도 → 그래도 안 되면 사용자 로그인
 │   └─ collect.collect_rainbow()   비교과 목록 3쪽 + 처음 보는 것만 상세
 ├─ pipeline.process()   (네트워크 없는 핵심 로직)
 │   ├─ 출결 변동 계산(첫 실행은 기준만 저장)
 │   ├─ 새 과제 계산(첫 실행은 기준만 저장)
 │   ├─ 비교과: 신청가능 + 마감 전인 새 글만 AI 판단 → 대기 목록(첫 실행은 추천작만)
 │   ├─ 공지: 최근 7일 안의 새 글만 AI 판단 → 대기 목록
 │   ├─ events.build_events(): 마감일 있는 과제 전부 + 학사일정 → 캘린더 일정
 │   └─ digest_due()면 build_digest(): 대기 목록 + 72시간 안 마감 + 마감일 없는 미제출 + AI 요약
 ├─ data/last_run.json, data/cau_calendar.ics 기록 (dry-run이면 digest_preview.html도)
 └─ (dry-run 아니면) google_api: 캘린더 동기화 → 로그인 필요/출결 즉시 알림 → 정리 메일 → state 저장
```

`--dry-run`은 구글에 보내지 않고 **상태(state.json)도 저장하지 않는다**. 같은 결과를 몇 번이고 다시 볼 수 있다.

## 모듈

| 파일 | 역할 |
|---|---|
| `cli.py` | 명령: `run`(`--dry-run`, `--force-digest`, `--no-mail`, `--no-calendar`, `--skip-rainbow`, `--show-browser`, `--no-interactive`), `login`, `google-auth`, `test-ollama`, `test-mail`, `check` |
| `config.py` | `config.toml` 읽기. 환경 변수 `CAU_CONFIG`, `CAU_DATA_DIR`로 바꿀 수 있음(테스트용) |
| `browser.py` | Playwright 세션, 로그인 감지(쿠키로 요청해 판단), 요청 도우미(`post_form`, `post_json`, `get`), `polite_pause` |
| `collect.py` | 실제 요청을 보내 수집. `ENOTICE_TYPES` 분류 코드표 |
| `parse.py` | 응답 JSON/HTML → 자료형. 네트워크 없음. 접속 주소 상수(`CAU_EADV_BASE` 등 환경 변수로 테스트 때 교체) |
| `models.py` | `Assignment`, `AcademicEvent`, `Attendance`, `Program`, `Notice`, `CalEvent` |
| `ai.py` | Ollama 클라이언트(설치 모델 자동 선택, `think: false`, `num_ctx` 8192, 빈 답이면 오류), 묶음 판단(공지 5건·비교과 5건, 답 형식이 틀리면 반으로 나눠 다시 물음), 모델 답을 글과 대조해 고치는 규칙(`apply_notice_result`, `apply_program_result`), 키워드 대체 판단, 요약 |
| `pipeline.py` | 판단 대상 선별, 대기 목록, 정리 메일 주기(날짜 기준 3일 + `digest_hour` 이후), `Digest` |
| `events.py` | 캘린더 일정 변환. 이벤트 ID는 `cau` + sha1 32자(구글 ID 규칙 0-9a-v) |
| `google_api.py` | OAuth(`calendar.app.created`, `gmail.send`만), 캘린더 생성·동기화(같은 ID 409면 update, 내용 지문이 같으면 건너뜀), Gmail 발송 |
| `notify.py` | 정리 메일·출결 알림·로그인 필요 메일 HTML |
| `ics.py` | `.ics` 파일 쓰기(RFC 5545 줄 접기) |
| `state.py` | `data/state.json` 읽기/쓰기 |

## data/ 폴더 (커밋 금지)

| 파일 | 내용 |
|---|---|
| `auth_state.json` | 학교 사이트 쿠키(Playwright storage state). 비밀번호 없음 |
| `google_token.json` | 구글 OAuth 토큰 |
| `state.json` | `seen_programs`, `seen_notices`, `pending{programs,notices,assignments,attendance_changes}`, `known_assignments`, `attendance`, `google{calendar_id,fingerprints}`, `last_digest_at`, `last_login_alert` |
| `last_run.json` | 이번 실행의 수집 결과·AI 판단·오류(공모전 증빙용) |
| `cau_calendar.ics`, `digest_preview.html`, `run.log` | 결과 파일, 미리보기, 로그 |

## 캘린더 규칙

- 미제출 과제·퀴즈: `📌[과목] 제목`, 빨강(colorId 11), 마감 1시간 전~마감(시작~끝이 12시간 이내면 그 구간), 알림 하루 전·3시간 전
- 제출 완료: `✅`, 회색(8), 알림 없음
- 학사일정: `🎓`, 파랑(9), 종일(종료일 다음 날까지)
- 캘린더 이름: `CAU 학사 (자동)` — 앱이 만든 캘린더에만 쓴다

## 테스트

`python -m pytest -q` — 27개.
- `tests/test_parse.py`: 파서·파이프라인·정리 메일 주기
- `tests/test_ai_google.py`: 가짜 Ollama로 묶음 판단·대체·모델 자동 선택·`<think>` 처리, 가짜 HTTP로 캘린더 동기화·Gmail MIME
- `tests/test_ai_judging.py`: 실제 Ollama에서 확인한 문제 재현(생각 끄기, 빈 답이면 묶음 나누기, 재입학·캠퍼스 대상 규칙, 소프트웨어학부 본문 범위)
- `tests/test_integration.py` + `tests/fake_cau.py`: 가짜 e-Advisor·레인보우·학과 서버 + 실제 Playwright 브라우저로
  `run --dry-run` 전체 실행(로그인 감지 → 수집 → 결과 파일 → 두 번째 실행 세션 재사용).
  Playwright chromium이 없으면 건너뜀(`python -m playwright install chromium`).

## AI 판단 방식 (2026-12-07부터)

1. 모델은 공지마다 `kind`(해당없음/수강과목/학사필수/진로직결/일반) → `reason` → `score` 순서로 답한다. 비교과는 `eligible`과 `kind`(해당없음/진로직결/도움/일반).
2. 코드는 글에서 확인할 수 있는 것만 다시 본다. 고친 항목은 `judged_by`가 `ollama:<모델>+규칙`이 되고 이유가 규칙 문장으로 바뀐다.
   - 제목에 재입학·편입·전과·신입생·졸업대상자가 있고 `profile`에 그 낱말이 없으면 2점 이하(4학년이라고 적으면 졸업은 제외)
   - 출처가 e-Class 과목공지면 8점 이상
   - "학사필수"인데 학사 낱말(`ACADEMIC_WORDS`)이 없거나, "진로직결"인데 진로 낱말(`CAREER_WORDS`)이 없으면 5점(비교과는 6점)으로 낮춤
   - 비교과 상세의 `대상 캠퍼스 > …` 줄이나 제목 `[서울]`이 내 캠퍼스가 아니면 신청 불가, 대상 제한이 글에 없는데 모델이 불가라고 하면 가능으로 고침
3. 연결 오류·시간 초과는 다시 묻지 않고 그 묶음만 키워드로 대체한다.
