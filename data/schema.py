"""테이블(=구글 시트 워크시트) 구조 정의.

컬럼을 추가하면 구글 시트 모드에서 앱 시작 시 시트 맨 오른쪽에 자동으로 추가됩니다.
모든 값은 문자열로 저장됩니다.
"""

TABLES = {
    # 부서: 청소년부, 어린이부, 청년부 ...
    "departments": ["id", "name", "sort", "active", "note", "created_at"],
    # 반: 중1 남자반 ...  merged_into = 합쳐진 대상 반 id, year = 학년도(반은 해마다 새로 만듦)
    "classes": ["id", "dept_id", "year", "name", "grade", "gender", "sort", "active",
                "merged_into", "note", "created_at"],
    # 학생 개인정보 (학년도마다 한 줄: year = 학년도, prev_id = 지난 학년도의 같은 학생 id)
    "students": ["id", "dept_id", "year", "prev_id", "class_id", "name", "gender", "birth", "phone",
                 "school", "grade", "father_name", "father_phone", "mother_name",
                 "mother_phone", "address", "photo_file_id", "baptism", "status",
                 "consent_privacy", "consent_photo", "consent_date", "consent_guardian",
                 "note", "registered_at", "left_at", "updated_at"],
    # 반 이동 이력 (합치기/나누기/진급/개별이동)
    "class_history": ["id", "student_id", "from_class_id", "to_class_id", "date",
                      "reason", "moved_attendance", "by", "created_at"],
    # 교사/교역자/임원 계정 + 개인정보
    # years = 교사로 섬기는 학년도 (쉼표 구분, 비우면 모든 학년도)
    "staff": ["id", "dept_ids", "years", "name", "phone", "email", "birth", "address",
              "position", "ministry", "role", "class_ids", "username",
              "password_hash", "active", "note", "created_at",
              "student_id"],  # 임원팀·예배팀 학생 계정이면 그 학생 id (개인정보는 학생 기록과 함께 바뀜)
    # 출석 (class_id = 출석 당시 반)
    "attendance": ["id", "date", "dept_id", "class_id", "student_id", "status",
                   "reason", "checked_by", "updated_at"],
    # 심방 기록
    "visits": ["id", "student_id", "date", "method", "content", "prayer",
               "private_memo", "excused", "by", "created_at"],
    # 새친구 정착 관리
    "newcomers": ["id", "student_id", "dept_id", "first_visit", "inviter", "stage",
                  "care_staff_id", "note", "created_at", "updated_at"],
    # 임원·예배팀 등 그룹
    "groups": ["id", "dept_id", "year", "name", "kind", "note", "created_at"],
    "group_members": ["id", "group_id", "student_id", "staff_id", "position",
                      "note", "created_at"],
    # 팀(그룹) 모임: 그룹·날짜마다 한 줄. qt/songs 는 예배팀에서만 씀
    "team_meetings": ["id", "group_id", "date", "title", "place", "qt", "songs", "plan", "result",
                      "updated_by", "updated_at", "created_at"],
    # 팀 모임 출석 (group_members 처럼 student_id 와 staff_id 중 하나만 채움)
    "team_attendance": ["id", "group_id", "date", "student_id", "staff_id", "status", "reason",
                        "checked_by", "updated_at"],
    # 팀 모임 자료 (QT·악보·회의자료 파일)
    "team_files": ["id", "group_id", "date", "category", "title", "file_id", "file_name",
                   "uploaded_by", "created_at"],
    # 연간 계획
    "plans": ["id", "dept_id", "year", "date", "end_date", "title", "category",
              "description", "owner", "status", "created_at",
              "time", "end_time", "owner_id"],  # HH:MM, 비우면 종일. end_time 은 끝나는 날(end_date, 없으면 그날)의 시각. owner_id = 등록한 계정
    # 자료실 (파일)
    "documents": ["id", "dept_id", "year", "title", "category", "file_id",
                  "file_name", "share_officer", "uploaded_by", "note", "created_at"],
    # 예산 항목 (category = 결산서의 구분, name = 세부항목, event_date = 행사 일시: 자유 입력)
    "budget_items": ["id", "dept_id", "year", "category", "name", "amount",
                     "note", "created_at", "event_date"],
    # 예산 집행 (kind = 결산서의 세부내역: EXPENSE_KINDS, 행사가 아니면 빈칸)
    "expenses": ["id", "dept_id", "year", "date", "item_id", "title", "amount",
                 "participants", "content", "receipt_file_id", "status",
                 "requested_by", "approved_by", "approved_at", "note", "created_at", "kind",
                 # requested_id = 등록한 계정 id, first_* = 1차(회계) 승인. approved_* 는 2차(부장집사) 승인 또는 반려
                 "requested_id", "first_approved_by", "first_approved_at"],
    # 주일 예배 보고서 (부서·날짜별 1건) — 본문/제목/설교문은 '설교' 화면에서 등록
    "reports": ["id", "dept_id", "date", "prayer", "preacher", "scripture", "sermon_title",
                "sermon_text", "sermon_file_id", "sermon_file_name", "notes", "events",
                "updated_by", "updated_at", "created_at",
                "newcomer_count"],  # 새친구 인원 직접 입력 (빈칸 = 자동 집계)
    # 교사 출결 (status: 출석/결석)
    "staff_attendance": ["id", "date", "dept_id", "staff_id", "status", "reason", "updated_at"],
    # 주일 헌금 (kind: 주정헌금/십일조 ...)
    "offerings": ["id", "dept_id", "date", "kind", "count", "amount", "updated_by", "updated_at"],
    # 반별 메모 (출석 체크 때 교사가 적는 새가족·공유사항)
    "class_notes": ["id", "date", "dept_id", "class_id", "memo", "by", "updated_at"],
    # 기능개선 의견 (image_ids = 쉼표로 구분한 파일 id, status: FEEDBACK_STATUS)
    "feedback": ["id", "dept_id", "title", "content", "image_ids", "status", "reply", "reply_by",
                 "by", "by_id", "created_at", "updated_at"],
    # 접근/변경 기록
    "audit_log": ["id", "ts", "user", "action", "table", "record_id", "detail"],
    # 설정 (key-value)
    "settings": ["id", "key", "value"],
}

DEFAULT_SETTINGS = {
    "absence_alert_weeks": "2",      # 연속 결석 N회 이상이면 알림
    "absence_escalate_weeks": "4",   # 연속 결석 N회 이상이면 교역자에게 상향 알림
    "newcomer_settle_weeks": "8",    # 새친구 정착 확인 기간(주)
    "newcomer_settle_count": "4",    # 기간 중 출석 N회 이상이면 정착
    "retention_years": "3",          # 졸업/이동 후 개인정보 보관 기간(년)
    "attendance_weekday": "6",       # 출석 기준 요일 (0=월 ... 6=일)
    "offering_kinds": "주정헌금,십일조,일천번제,감사헌금,무명",  # 예배보고서 헌금 항목
}

ATTENDANCE_STATUS = ["출석", "결석", "지각", "온라인", "기타"]
PRESENT_STATUS = {"출석", "지각", "온라인", "기타"}  # 결석만 결석, 나머지는 모두 출석으로 집계
STUDENT_STATUS = ["재적", "새친구", "휴면", "졸업", "이동"]
VISIT_METHODS = ["전화", "문자", "방문", "만남", "기타"]
NEWCOMER_STAGES = ["등록", "정착중", "정착완료", "반배정완료", "중단"]
EXPENSE_STATUS = ["요청", "1차승인", "승인", "반려"]  # 요청 → 회계 1차 → 부장집사 2차(승인)
EXPENSE_WAITING = {"요청", "1차승인"}
EXPENSE_KINDS = {"임대비": "차량, 숙소 등", "행사비": "물품구입, 식사, 간식 등", "기타": ""}  # 결산서 세부내역: 설명
FEEDBACK_STATUS = ["접수", "검토중", "완료", "보류"]
PLAN_CATEGORIES = ["예배", "행사", "수련회", "교육", "봉사", "기타"]
DOC_CATEGORIES = ["연간계획", "공과/교안", "행사자료", "회의록", "양식", "기타"]
GROUP_KINDS = ["임원", "예배팀", "찬양팀", "기타"]  # '임원'은 임원팀 화면, 나머지는 예배팀 화면에 나옴
TEAM_FILE_CATEGORIES = {"officers": ["회의자료", "회의록", "사진", "기타"],
                        "worship": ["악보", "QT", "콘티", "음원", "기타"]}
