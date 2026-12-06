# 학교 사이트에서 실제로 확인한 요청·응답 형식

2026-12-03~04에 로그인한 브라우저로 직접 확인한 내용. 사이트가 바뀌면 이 문서부터 고친다.
**공식 API가 아니라 웹 화면이 스스로 부르는 내부 요청**이므로 언제든 바뀔 수 있다.

## e-Advisor (`https://eadvisor.cau.ac.kr`)

- 로그인: `/login/loginForm.do`. 로그인 안 된 요청은 이 주소로 리다이렉트된다.
  로그인 페이지에 **봇 탐지 스크립트(stclab botmanager)**가 있다 → 자동 로그인 금지, 사용자가 직접 로그인.
- 모든 ajax는 `POST`, `application/x-www-form-urlencoded`, `X-Requested-With: XMLHttpRequest`. CSRF 토큰 없음.
- **`stdNo` 파라미터는 빈 문자열이다**(페이지 변수 `var pStdNo = ""`). 서버는 로그인 세션으로 학생을 구분한다.

| 요청 | 파라미터 | 응답 |
|---|---|---|
| `/learningSupport/schedule/ajax/selectPresSchedList.do` | `stdNo` | JSON `memPreschedList[]`: `schedTodo`(제목), `sbjtNoNm`(과목), `sbjtNo`, `schedDetailTypeNm`(과제/퀴즈 및 설문), `doneYn`, `schedFrDate2`·`schedToDate2` |
| `/learningSupport/schedule/ajax/selectAcademicCalendarList.do` | `stdNo` | JSON `memAcademicCalendar[]`: `menuNm`, `frDt`·`toDt`, `frDt2`·`toDt2`("12.01"), `year` |
| `/learningSupport/currentstate/main.do` (GET) | — | HTML. 과목 버튼 `button[onclick^="setSubjectInfo"]`에 `data-year/shtm/campcd/sust/sbjtno/clssno`, 과목명은 안의 `h6` |
| `/learningSupport/currentstate/ajax/getSubjectInfo.do` | `year, shtm, campCd, sust, sbjtNo, clssNo` | HTML. `div.attitude > div.row > div.col` 2개(전자출결, 이클래스), 각 `li`에 `결석<strong>n</strong>`, `지각<strong>n</strong>` |
| `/enotice/notice/ajax/getNoticePageList.do` | `alarmSubType`, `displayRow`(20), `displayMain`("N") | HTML `<li class="row"><a href=…>제목</a><span class="date col">YYYY.MM.DD</span></li>` |

### 날짜 형식 (실수하기 쉬운 부분)

- 학습일정 마감 `schedToDate2`: `"2026-12-06T1459Z"` = **UTC**. 한국 시간 23:59. 마감일 없는 항목은 `"TZ"`.
  `schedToDate`/`schedToTime`("02:59 PM")은 UTC 기준 표시라 쓰지 않는다.
- 학사일정 `frDt`·`toDt`: **밀리초 타임스탬프 정수**(예: `1796050800000` = 2026-12-01 00:00 KST).
  숫자를 YYYYMMDD로 읽으면 "1796년"이 된다(실제로 났던 버그). `year` 필드는 학기 기준이라 날짜와 다를 수 있음.

### eNotice 분류 코드 (`alarmSubType`)

| 코드 | 이름 | 비고 |
|---|---|---|
| 01 | e-Advisor | 링크가 `javascript:common.doBoardPop(...)` |
| 02 | 학교 홈페이지 | `www.cau.ac.kr/cms/FR_CON/BoardView.do?...` |
| 03 | 포탈 | 2024년 글까지 섞임 |
| 04 | 학술정보원(안성) | |
| 05 | 학술정보원(서울) | |
| 06 | 학술정보원(법학) | |
| 07 | e-Class 과목공지 | `eclass3.cau.ac.kr/courses/…/discussion_topics/…` |
| 08 | 단과대 | **2022년 글에서 멈춤 → 사용 안 함** |
| 09 | 전자출결 | 비어 있음 |
| 10 | Rainbow | |
| 11 | 중앙인 | |

기본 사용: `02, 07, 03, 11, 04`.

## 레인보우 (`https://rainbow.cau.ac.kr`)

- 비교과 목록: `GET /site/reservation/lecture/lectureList?menuid=001002002&submode=lecture&reservegroupid=1&currentpage=N`
  (GET의 `currentpage`로 쪽 넘김 확인). 로그인 필요. 안 되면 `/site/inc/message/autherror?...`로 리다이렉트.
- 목록 HTML: 한 쪽에 `table tbody tr` 18줄 = 데이터 10줄(`td` 7개) + 빈 줄 8줄(`td` 1개).
  `td`: 번호 / 제목 링크(`lectureDetail?…&lecturegroupid=ID`) / 신청기간 `YYYY-MM-DD ~<br>YYYY-MM-DD` / 수강기간 / 역량 아이콘 `img[alt]` / 마일리지 / 상태("신청가능")
- 상세: `lectureDetail?...&lecturegroupid=ID`. 본문은 `#container` 텍스트 중 "과정유형"부터 "회차 보기" 전까지.
- e-Advisor 바로가기 주소 `/index.jsp?prevurl=...`로 통합 로그인이 되는 경우가 있어 먼저 시도한다.

## 소프트웨어학부 (`https://cse.cau.ac.kr`) — 공개

- 목록: `GET /sub05/sub0501.php` (공지사항&뉴스), 2쪽은 `?offset=2`. **1쪽은 대부분 "공지" 고정글** → 2쪽까지 읽는다.
- 행: `table tbody tr`, 제목 `td.aleft a[href*="uid="]`, 날짜 `YYYY.MM.DD`, 고정글은 `span.tag` "공지". 제목에 `\'`가 섞여 나옴.
- 상세: `?nmode=view&code=oktomato_bbs05&uid=ID&offset=1`. `.board` 안의 구조(2026-12-07 확인):
  `div.header`(제목, 날짜·작성자·"조회수: n") → `div.detail`(안에 `div.files` 첨부 이름 + 본문) →
  `table.prev-next-article`(이전글·다음글 제목) → `div.buttons` → `form#listpage_form`(아래쪽 목록, **다른 공지 제목이 전부 들어 있음**).
  본문은 **`.board .detail`만** 읽는다. `.board` 전체 텍스트를 읽으면 다른 공지 제목이 섞여 키워드 판단이 틀린다(실제로 났던 버그).
  본문이 그림뿐인 글은 첨부 이름만 나온다.

## 예술공학부 (`https://artech.cau.ac.kr`) — 공개, Next.js + GraphQL

- `POST /api/graphql`, JSON.
  - 목록: `query newsListQuery($skip:Int,$take:Int,$queryNotice:Boolean){ newsList(skip:$skip,take:$take,queryNotice:$queryNotice){ id createdAt isNotice type title } }`
    `queryNotice: true`면 고정 공지, `false`면 일반 공지 → 둘 다 받아 합친다.
  - 상세: `query news($id:Int){ news(id:$id){ id content } }` (`content`는 HTML)
- `createdAt`은 UTC ISO 문자열 → KST 날짜로 변환.
- 글 주소: `/news/{id}`.

## 로컬 Ollama (`http://localhost:11434`) — 사용자 PC에서 실제로 확인 (2026-12-07)

- 설치 모델 `qwen3.5:4b`(4.2B, Q4_K_M, capabilities: completion·vision·tools·**thinking**).
- `/api/chat`에 `think`를 주지 않으면 이 모델은 생각을 한다. 생각은 `message.thinking`에, 답은 `message.content`에 따로 온다.
- **기본 문맥 길이는 4096 토큰**이다. 공지 10건 묶음(입력 842 토큰)을 보내면 생각이 3254 토큰을 써서 4096에 닿고,
  `done_reason: "length"`, `content: ""`(빈 답)로 끝난다(약 59초). → 예전의 "JSON을 찾지 못함: ''"의 원인.
- `"think": false`를 주면 같은 요청이 약 6초에 형식에 맞는 JSON으로 끝난다(생성 331 토큰).
- `think: true` + `num_ctx: 16384`도 답은 나오지만 91초가 걸리고 판단이 더 정확하지도 않았다 → 생각은 끈다.
- 생각을 끈 4B 모델의 실수 유형: 재입학·졸업대상자 안내를 "학사필수"로, 기업 이름만 있는 글을 "진로직결"로,
  대상 제한이 없는 프로그램을 "신청 불가"로 답함 → `ai.apply_notice_result`/`apply_program_result`가 글과 대조해 고친다.
- 속도: 공지 44건(5건 묶음 9번) 약 42초, 비교과 24건 약 22초, 요약 약 2초.
