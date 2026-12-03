# CAU 학사 비서 (cau-assistant)

CAU e-Advisor와 레인보우시스템의 정보를 **내 PC의 로컬 AI(Ollama)**로 정리해서
**구글 캘린더(→ 아이폰 캘린더)**와 **Gmail**로 보내 주는 개인용 자동화 도구입니다.

```
[e-Advisor]  학습일정(이클래스 과제·퀴즈) · 학사일정 · 과목별 출결(결석/지각)
[레인보우]    새로 올라온 비교과프로그램 목록 + 상세 내용
      │  Playwright(Edge)로, 내가 직접 로그인한 세션을 그대로 사용 (비밀번호 저장 안 함)
      ▼
[로컬 AI · Ollama]  비교과 관련도 0~10점 판단, 신청 가능 대상인지 판단, 하루 브리핑 작성
      │  학사정보는 PC 밖의 AI 서비스로 보내지 않음
      ▼
[구글 캘린더]  'CAU 학사 (자동)' 캘린더에 과제 마감·학사일정·추천 비교과 신청마감 등록
[Gmail]        출결 변동 · 마감 임박 과제 · 새 과제 · AI 추천 비교과 · AI 브리핑 메일
```

> 학교의 공식 기능이 아닌 **개인용 비공식 도구**입니다. e-Advisor 웹 화면이 스스로 호출하는 요청을
> 본인 로그인 세션으로 하루 두 번 읽기만 합니다. 학교 사이트 구조가 바뀌면 동작하지 않을 수 있습니다.

---

## 1. 파이썬 환경 (Anaconda Prompt에서)

```bat
cd 압축을_푼_폴더\cau-assistant
conda create -n cau python=3.12 -y
conda activate cau
pip install -r requirements.txt
```

브라우저는 Windows에 깔려 있는 **Edge**를 씁니다. 따로 설치할 필요가 없습니다.
Edge로 안 되면 `python -m playwright install chromium`을 실행하고 `config.toml`에서 `channel = "chromium"`으로 바꾸세요.

## 2. 설정 파일

`config.example.toml`을 복사해서 이름을 `config.toml`로 바꾸고, `email`(알림 받을 Gmail)과 `profile`(AI가 읽는 자기소개)을 고칩니다.

## 3. Ollama (로컬 AI)

1. https://ollama.com 에서 Windows용을 설치합니다. 설치되어 있으면 건너뜁니다.
2. 모델 받기 (약 4.7GB): `ollama pull qwen2.5:7b`
3. 연결 확인: `python -m cau_assistant test-ollama`
   → `성공: qwen2.5:7b → 관련도 9/10 ...`처럼 나오면 됩니다.

Ollama가 꺼져 있으면 도구는 멈추지 않고 **키워드 점수**로 대신 판단합니다.

## 4. Google Cloud 설정 (처음 한 번, 약 10분)

1. https://console.cloud.google.com 에서 새 프로젝트를 만듭니다 (예: `cau-assistant`).
2. **API 및 서비스 → 라이브러리**에서 **Google Calendar API**와 **Gmail API**를 각각 "사용"으로 켭니다.
3. **Google 인증 플랫폼(OAuth 동의 화면)**을 엽니다.
   - 앱 이름, 지원 이메일, 개발자 연락처를 입력합니다.
   - 대상(Audience)은 **외부(External)**로 하고, **테스트 사용자**에 내 Gmail 주소를 추가합니다.
4. **클라이언트 → 클라이언트 만들기 → 애플리케이션 유형: 데스크톱 앱**을 선택하고, 만든 뒤 JSON을 다운로드합니다.
5. 받은 파일 이름을 `credentials.json`으로 바꿔 이 폴더에 넣습니다.
6. `python -m cau_assistant google-auth`를 실행합니다. 브라우저가 열리면 내 계정으로 허용합니다.
   "확인되지 않은 앱" 경고가 나오면 **고급 → 이동**을 누릅니다. 내가 만든 앱이라 정상입니다.
7. `python -m cau_assistant test-mail`을 실행해 시험 메일이 오는지 확인합니다.

요청하는 권한은 두 가지뿐입니다.
- **이 앱이 만든 캘린더만** 읽고 쓰기 (`calendar.app.created`): 기존 개인 일정에는 접근하지 않습니다.
- **메일 보내기만** (`gmail.send`): 받은편지함은 읽지 못합니다.

> 앱이 "테스트" 상태이면 구글 로그인이 **7일마다 만료**됩니다. 만료되면 다음 실행 때 로그인 창이 자동으로 뜹니다.
> OAuth 화면에서 "프로덕션으로 게시"가 가능하면 게시하면 만료되지 않습니다.

## 5. 학교 시스템 로그인 (세션 저장)

```bat
python -m cau_assistant login
```

Edge 창이 뜨면 **e-Advisor에 직접 로그인**합니다. 레인보우 로그인 화면이 나오면 거기에도 로그인합니다.
비밀번호는 저장하지 않고, 로그인된 세션(쿠키)만 `data/auth_state.json`에 저장합니다.
나중에 세션이 끊기면 실행할 때 창이 다시 뜹니다. 5분 안에 로그인하지 않으면 "로그인이 필요합니다" 메일이 옵니다.

## 6. 실행

```bat
python -m cau_assistant run --dry-run   :: 구글에 보내지 않고 결과만 확인 (처음엔 이것부터)
python -m cau_assistant run             :: 캘린더 등록 + 메일 발송
```

- 결과 기록: `data/last_run.json` (수집한 과제·출결·추천 비교과·AI 판단 이유)
- 캘린더 파일: `data/cau_calendar.ics` (애플 캘린더 등에 직접 가져오기용)
- 로그: `data/run.log`
- 첫 실행에서는 출결·과제를 **기준으로 저장만** 하고, 두 번째 실행부터 변동을 알립니다.
- 첫 실행에서는 최근 비교과 약 30건을 AI가 한꺼번에 판단하므로 몇 분 걸릴 수 있습니다.

## 7. 매일 자동 실행 (작업 스케줄러)

`cau` 환경을 켠 PowerShell에서 실행합니다.

```powershell
powershell -ExecutionPolicy Bypass -File .\register_task.ps1
```

매일 08:30과 20:30에 실행됩니다. PC가 꺼져 있었으면 켜진 뒤 바로 실행합니다.
해제하려면 `Unregister-ScheduledTask -TaskName "CAU 학사 비서" -Confirm:$false`를 실행합니다.

## 8. 아이폰 캘린더에서 보기

1. 아이폰 **설정 → 캘린더 → 계정 → 계정 추가 → Google**에서 같은 구글 계정을 추가하고 "캘린더"를 켭니다.
2. 'CAU 학사 (자동)' 캘린더가 안 보이면 아이폰 사파리에서 https://calendar.google.com/calendar/syncselect 를 열고 체크합니다.

## 일정 색과 알림 규칙

| 종류 | 표시 | 알림 |
|---|---|---|
| 미제출 과제·퀴즈 | 📌 빨강, 마감 1시간 전~마감 | 하루 전, 3시간 전 |
| 제출 완료 | ✅ 회색 | 없음 |
| 학사일정 | 🎓 파랑, 종일 | 없음 |
| AI 추천 비교과 | 🌈 초록, 신청 마감일 종일 | 마감 전날 오전 9시 |

## 데이터와 보안

- `config.toml`, `credentials.json`, `data/` 폴더에는 개인정보와 인증 정보가 들어 있습니다. **다른 사람과 공유하거나 깃허브에 올리지 마세요.** (`.gitignore`에 넣어 두었습니다.)
- AI 판단과 브리핑은 `localhost`의 Ollama에서만 실행됩니다.
- 학교 서버에는 요청 사이마다 잠깐씩 쉬며, 한 번 실행할 때 수십 번 이하로만 요청합니다.

## 테스트

```bat
pip install pytest
python -m pytest -q
```
