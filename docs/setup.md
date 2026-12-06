# 설치·실행 안내

e-Advisor 과제·학사일정은 **구글 캘린더(→ 아이폰 캘린더)**에 자동 등록하고,
레인보우 비교과와 학교·학과 공지는 **로컬 AI(Ollama)**가 골라서 **3일마다 Gmail 정리 메일**로 보내 주는 개인용 도구입니다.

```
[e-Advisor]    학습일정(이클래스 과제·퀴즈) · 학사일정 · 과목별 출결
               eNotice 주요공지(학교 홈페이지 · e-Class 과목공지 · 포탈 · 중앙인 · 안성 학술정보원)
[레인보우]      비교과 목록 + 상세
[학과 홈페이지]  소프트웨어학부 공지사항&뉴스 · 예술공학부 공지사항
        │  내가 직접 로그인한 브라우저 세션만 사용 (비밀번호 저장 안 함)
        ▼
[로컬 AI · Ollama]  공지·비교과마다 '나에게 중요한 정도' 0~10점과 이유, 정리 메일 요약
        │  학사정보는 PC 밖 AI 서비스로 보내지 않음
        ▼
[구글 캘린더]  과제·퀴즈 마감(기간 제한 없이 전부) + 학사일정 → 'CAU 학사 (자동)' 캘린더
[Gmail]        3일마다 정리 메일 1통 (결석·지각이 늘면 그때그때 따로 알림)
```

> 학교의 공식 기능이 아닌 **개인용 비공식 도구**입니다. e-Advisor 웹 화면이 스스로 부르는 요청을
> 본인 로그인 세션으로 하루 두 번 읽기만 합니다.

---

## 0. 지금 상태 점검 (언제든)

```bat
cd %USERPROFILE%\CAU-assistant
python -m cau_assistant check
```

❌가 붙은 항목 옆에 해야 할 일이 나옵니다.

## 1. 받기·설치 (처음 한 번)

```bat
cd %USERPROFILE%
git clone https://github.com/seonizz/CAU-assistant.git
cd CAU-assistant
python -m pip install -r requirements.txt
copy config.example.toml config.toml
notepad config.toml
```

`config.toml`에서 `email`을 알림 받을 Gmail로 바꾸고, 필요하면 `profile`(AI가 읽는 자기소개)을 고칩니다.
이미 받아 둔 경우에는 `cd %USERPROFILE%\CAU-assistant` 다음 `git pull`만 하면 됩니다.

브라우저는 Windows의 **Edge**를 씁니다(따로 설치 불필요).

## 2. Ollama (로컬 AI)

1. https://ollama.com 에서 Windows용 설치 → 설치 후 Ollama 앱이 켜져 있어야 합니다(작업 표시줄 오른쪽 아이콘).
2. 모델 받기: `ollama pull qwen3.5:4b` (사용자 PC에 설치된 모델. 설정한 모델이 없으면 설치된 모델을 자동으로 씀)
3. 확인: `python -m cau_assistant test-ollama`

Ollama가 없어도 도구는 멈추지 않고 **키워드 점수**로 대신 판단합니다.
AI는 공지와 비교과를 5건씩 **묶어서** 판단하고, 마감된 비교과·일주일 넘은 공지는 판단하지 않아서 첫 실행도 AI 판단은 1~2분이면 끝납니다.
`test-ollama`는 실제 실행과 같은 방식으로 6건을 판단해 점수·이유를 보여 줍니다. "성공: … 6건을 모두 판단"이 나오면 정상입니다.

## 3. 시험 실행 (구글 설정 전에 가능)

```bat
python -m cau_assistant run --dry-run
```

- Edge 창이 하나 **새로** 뜹니다. 주소창 아래에 **"자동화된 테스트 소프트웨어에 의해 제어되고 있습니다"** 문구가 있는 창입니다.
  **그 창에서** e-Advisor에 로그인하세요(평소 쓰는 Edge가 아님). 레인보우 로그인 화면이 나오면 거기도 로그인합니다.
- 로그인이 끝날 때까지 그 창을 닫지 마세요. 끝나면 프로그램이 알아서 닫습니다.
- 결과
  - `data\last_run.json`: 수집한 과제·출결·공지·AI 판단 이유
  - `data\cau_calendar.ics`: 캘린더에 들어갈 일정
  - `data\digest_preview.html`: 정리 메일 미리보기 (더블클릭)
- `--dry-run`은 구글에 아무것도 보내지 않고, 상태도 저장하지 않습니다(몇 번 돌려도 같은 결과).

## 4. Google Cloud 설정 (처음 한 번, 약 10분)

1. https://console.cloud.google.com → 새 프로젝트(예: `cau-assistant`)
2. **API 및 서비스 → 라이브러리**에서 **Google Calendar API**, **Gmail API** 각각 "사용"
3. **Google 인증 플랫폼(OAuth 동의 화면)**: 앱 이름·지원 이메일·개발자 연락처 입력 → 대상 **외부** → **테스트 사용자**에 내 Gmail 추가
4. **클라이언트 → 클라이언트 만들기 → 데스크톱 앱** → 만든 뒤 JSON 다운로드
5. 받은 파일 이름을 `credentials.json`으로 바꿔 `CAU-assistant` 폴더에 넣기
6. `python -m cau_assistant google-auth` → 브라우저에서 허용 ("확인되지 않은 앱" 경고가 나오면 **고급 → 이동**: 내가 만든 앱이라 정상)
7. `python -m cau_assistant test-mail` → 시험 메일 도착 확인

요청 권한은 두 가지뿐입니다: **이 앱이 만든 캘린더만**(기존 일정 접근 안 함), **메일 보내기만**(받은편지함 못 읽음).
앱이 "테스트" 상태이면 구글 로그인이 7일마다 만료되며, 만료되면 다음 실행 때 로그인 창이 자동으로 뜹니다.

## 5. 실제 실행

```bat
python -m cau_assistant run
```

- 과제·학사일정이 'CAU 학사 (자동)' 캘린더에 들어갑니다.
- 첫 실행에는 정리 메일을 **바로 한 통** 보냅니다(최근 7일 공지 + 지금 신청 가능한 추천 비교과).
  이후에는 **3일마다**, 오전 8시 이후 첫 실행에서 보냅니다.
- 정리 메일을 지금 받아 보려면 `python -m cau_assistant run --force-digest`
- 출결·과제 변동은 첫 실행에 기준만 저장하고 두 번째 실행부터 알립니다.

## 6. 매일 자동 실행

```powershell
cd $env:USERPROFILE\CAU-assistant
powershell -ExecutionPolicy Bypass -File .\register_task.ps1
```

매일 08:30, 20:30 실행(PC가 꺼져 있었으면 켜진 뒤 바로). 해제: `Unregister-ScheduledTask -TaskName "CAU 학사 비서" -Confirm:$false`
학교 로그인 세션이 끊겨 있으면 실행 때 로그인 창이 뜹니다. 5분 안에 로그인하지 않으면 "로그인이 필요합니다" 메일이 옵니다.

## 7. 아이폰에서 보기

아이폰 **설정 → 캘린더 → 계정 → 계정 추가 → Google**로 같은 계정 추가, "캘린더" 켜기.
'CAU 학사 (자동)'이 안 보이면 아이폰 사파리에서 https://calendar.google.com/calendar/syncselect 열고 체크.

## 캘린더·메일 규칙

| 종류 | 표시 | 알림 |
|---|---|---|
| 미제출 과제·퀴즈 | 📌 빨강, 마감 1시간 전~마감 | 하루 전, 3시간 전 |
| 제출 완료 | ✅ 회색 | 없음 |
| 학사일정 | 🎓 파랑, 종일 | 없음 |

정리 메일: AI 요약 → 🚨 출결 변동 → 📢 꼭 볼 공지(7점 이상, 이유 포함) → 🌈 추천 비교과(7점 이상, 신청 가능)
→ ⏰ 72시간 안 마감 과제 · ❔ 마감일 없는 미제출 · 🆕 새 과제 → 🗂 그 밖의 공지(출처별)·비교과.
주기·공지 출처·점수 기준은 `config.toml`에서 바꿀 수 있습니다.

## 보안

- `config.toml`, `credentials.json`, `data\` 폴더는 개인정보·인증 정보입니다. 공유·업로드하지 마세요(`.gitignore`에 포함).
- AI 판단과 요약은 내 PC의 Ollama에서만 실행됩니다.

## 자주 나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `No module named cau_assistant` | 프로젝트 폴더 밖에서 실행 | `cd $env:USERPROFILE\CAU-assistant` 후 실행 |
| `credentials.json 파일이 없습니다` | 구글 클라우드 설정 4단계를 안 했거나 파일이 다른 곳에 있음 | 아래 "credentials.json 옮기기" 참고 |
| `Move-Item ... client_secret_*.json`이 아무 말 없이 끝났는데 파일이 없음 | 와일드카드에 맞는 파일이 없으면 PowerShell은 에러 없이 넘어감 | `Get-ChildItem "$env:USERPROFILE\Downloads" -Filter *.json`으로 실제 파일 이름 확인 |
| 테스트 사용자 추가 시 "이메일 주소는 활성 상태인 Google 계정…과 연결되어 있어야 합니다" | 주소 오타·공백, 또는 콘솔 로그인 계정이 다름(학교 계정이면 외부 Gmail 추가가 막힐 수 있음) | 영문 상태로 다시 입력, 오른쪽 위 계정 확인. 안 되면 대상(Audience)에서 **앱 게시**(테스트 사용자 불필요, 7일 만료 없음) |
| `test-mailpython ...` invalid choice | 두 명령을 한 줄에 붙여 입력 | 한 줄에 한 명령 |
| `[로그인 필요]`에서 계속 기다림 | 평소 쓰는 Edge에서 로그인함 | 프로그램이 띄운 창(주소창 아래 "자동화된 테스트 소프트웨어에 의해 제어되고 있습니다")에서 로그인 |
| `TargetClosedError` | 프로그램이 띄운 창을 닫음 | 다시 실행, 끝날 때까지 창을 닫지 않기 |
| Ollama 경고 "키워드 판단으로 대신합니다" | Ollama 앱이 꺼져 있거나 모델 없음 | Ollama 앱 실행, `ollama list` 확인, 없으면 `ollama pull qwen3.5:4b` |
| `last_run.json`의 `judged_by`가 대부분 `keyword` | 예전 버전: 모델의 "생각"이 토큰을 다 써서 답이 비었음 | `git pull` 후 `python -m cau_assistant test-ollama` |
| ollama.com의 "Let's get you set up" 화면 | 웹사이트 가입 안내일 뿐 | 필요 없음. "Run a model locally"의 설치 명령만 PowerShell에서 실행 |
| `ollama run`을 했더니 `>>> Send a message` | 채팅 모드 | `/bye`로 나오기. 모델 받기만 하려면 `ollama pull` |

### credentials.json 옮기기

```powershell
Get-ChildItem "$env:USERPROFILE\Downloads" -Filter *.json | Sort-Object LastWriteTime -Descending | Select-Object -First 5 Name, LastWriteTime
Move-Item "$env:USERPROFILE\Downloads\실제_파일_이름.json" "$env:USERPROFILE\CAU-assistant\credentials.json"
python -m cau_assistant check
```

목록이 비어 있으면 https://console.cloud.google.com/auth/clients 에서 만든 클라이언트를 열고 다운로드(↓) 아이콘으로 JSON을 받는다.

## 테스트 (개발용)

```bat
python -m pip install pytest
python -m pytest -q
```
가짜 학교 서버로 로그인부터 결과 파일 생성까지 전체를 실행하는 통합 테스트가 포함돼 있습니다
(통합 테스트는 `python -m playwright install chromium` 후 실행).
