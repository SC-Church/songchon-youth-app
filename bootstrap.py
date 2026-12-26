"""앱 시작 시 초기화: 기본 설정, 최초 관리자 계정, (로컬 모드) 체험용 샘플 데이터."""
import logging
import random
from datetime import timedelta

import auth
import config
from data import store

log = logging.getLogger(__name__)


def init():
    if config.DATA_BACKEND == "local" and config.DEMO_SEED and not store.all("departments"):
        seed_demo()
    if not any(s.get("role") == "admin" and s.get("active") != "N" for s in store.all("staff")):
        pw = config.ADMIN_PASSWORD or "admin1234"
        store.insert("staff", {"name": "관리자", "role": "admin", "username": config.ADMIN_USERNAME,
                               "password_hash": auth.hash_pw(pw), "active": "Y",
                               "note": "최초 관리자 계정 - 비밀번호를 바꿔주세요"})
        log.warning("최초 관리자 계정 생성: %s (비밀번호는 ADMIN_PASSWORD 또는 admin1234)",
                    config.ADMIN_USERNAME)


def file_allowed(user, file_id):
    """파일 열람 권한: 학생 사진은 그 학생을 볼 수 있는 사람만, 영수증은 예산 권한자만."""
    if not user:
        return False
    # 사진은 여러 학년도의 같은 학생이 함께 쓰므로 그중 한 줄이라도 볼 수 있으면 허용
    owners = [s for s in store.all("students") if s.get("photo_file_id") == file_id]
    if owners:
        return any(auth.can_view_student(user, s) for s in owners)
    for e in store.all("expenses"):
        if e.get("receipt_file_id") == file_id:
            return auth.has(user, "budget_all") or auth.owns_expense(user, e)
    for d in store.all("documents"):
        if d.get("file_id") == file_id:
            if auth.is_member_role(user):
                return d.get("share_officer") == "Y"
            return auth.has(user, "docs")
    for r in store.all("reports"):
        if r.get("sermon_file_id") == file_id:
            return auth.has(user, "sermons")
    for f in store.all("team_files"):
        if f.get("file_id") == file_id:
            return auth.can_view_group(user, store.get("groups", f.get("group_id")))
    for f in store.all("feedback"):
        if file_id in (f.get("image_ids") or "").split(","):
            return auth.has(user, "feedback") and f.get("dept_id") in auth.allowed_dept_ids(user)
    return auth.is_full(user)


# ---------------------------------------------------------------- 샘플 데이터
LAST = list("김이박최정강조윤장임한오서신권황안송류홍")
FIRST = ["민준", "서연", "도윤", "서윤", "예준", "지우", "시우", "하은", "주원", "하린", "지호", "수아",
         "준서", "지아", "건우", "윤서", "현우", "채원", "우진", "다은", "선우", "예린", "유찬", "소율",
         "은우", "가은", "이안", "나은", "로운", "서아", "태윤", "연우"]
SCHOOLS = {"중": ["새빛중", "한별중", "푸른중"], "고": ["새빛고", "한별고", "은혜고"]}


def seed_demo():
    import services
    from data.schema import DEFAULT_SETTINGS
    rnd = random.Random(7)
    pw = auth.hash_pw("1234")
    for k, v in DEFAULT_SETTINGS.items():
        store.insert("settings", {"key": k, "value": v})
    youth = store.insert("departments", {"name": "청소년부", "sort": "1", "active": "Y"})
    kids = store.insert("departments", {"name": "어린이부", "sort": "2", "active": "Y"})
    store.insert("departments", {"name": "청년부", "sort": "3", "active": "Y"})
    year = str(services.today().year)
    classes = []
    sort = 0
    for lvl, school in (("중", "중"), ("고", "고")):
        for g in (1, 2, 3):
            for gender in ("남", "여"):
                sort += 1
                classes.append(store.insert("classes", {
                    "dept_id": youth["id"], "year": year, "name": f"{lvl}{g} {gender}자반", "grade": f"{lvl}{g}",
                    "gender": gender, "sort": str(sort), "active": "Y"}))
    for i, n in enumerate(["유년부 1반", "유년부 2반", "초등부 1반"]):
        store.insert("classes", {"dept_id": kids["id"], "year": year, "name": n, "sort": str(i + 1), "active": "Y"})

    students = []
    for c in classes:
        for _ in range(rnd.randint(3, 5)):
            ln = rnd.choice(LAST)
            g = c["grade"]
            yr = 2026 - (12 + int(g[1]) + (3 if g[0] == "고" else 0))
            students.append({
                "dept_id": youth["id"], "year": year, "class_id": c["id"], "name": ln + rnd.choice(FIRST),
                "gender": c["gender"], "birth": f"{yr}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}",
                "phone": f"010-{rnd.randint(1000, 9999)}-{rnd.randint(1000, 9999)}",
                "school": rnd.choice(SCHOOLS[g[0]]), "grade": g,
                "father_name": ln + rnd.choice(["성호", "재민", "동현", "영수"]),
                "father_phone": f"010-{rnd.randint(1000, 9999)}-{rnd.randint(1000, 9999)}",
                "mother_name": rnd.choice(LAST) + rnd.choice(["미영", "지은", "수진", "현주"]),
                "mother_phone": f"010-{rnd.randint(1000, 9999)}-{rnd.randint(1000, 9999)}",
                "address": f"서울시 OO구 OO로 {rnd.randint(1, 200)}", "status": "재적",
                "baptism": rnd.choice(["", "유아세례", "입교", "세례"]),
                "consent_privacy": "Y", "consent_photo": rnd.choice(["Y", "Y", "N"]),
                "consent_date": "2026-03-01", "consent_guardian": "보호자",
                "registered_at": "2025-03-02"})
    # 생일이 이번 주인 학생 한 명
    t = services.today()
    students[0]["birth"] = f"2012-{t.month:02d}-{min(t.day + 2, 28):02d}"
    students = store.insert_many("students", students)

    store.insert_many("staff", [
        {"name": "김전도사", "role": "admin", "username": "admin", "password_hash": pw, "active": "Y",
         "position": "전도사", "ministry": "청소년부 담당", "phone": "010-1111-2222", "dept_ids": ""},
        {"name": "박부장", "role": "head", "username": "head", "password_hash": pw, "active": "Y",
         "position": "부장집사", "ministry": "부장", "phone": "010-2222-3333", "dept_ids": youth["id"]},
        {"name": "이선생", "role": "teacher", "username": "teacher1", "password_hash": pw, "active": "Y",
         "position": "교사", "ministry": "중1 남자반 담임", "phone": "010-3333-4444",
         "dept_ids": youth["id"], "class_ids": classes[0]["id"]},
        {"name": "최선생", "role": "teacher", "username": "teacher2", "password_hash": pw, "active": "Y",
         "position": "교사", "ministry": "중1 여자반 담임, 찬양팀", "phone": "010-4444-5555",
         "dept_ids": youth["id"], "class_ids": classes[1]["id"]},
        {"name": "정회계", "role": "accountant", "username": "account", "password_hash": pw, "active": "Y",
         "position": "집사", "ministry": "회계", "dept_ids": youth["id"]},
        {"name": "한임원", "role": "officer", "username": "officer", "password_hash": pw, "active": "Y",
         "position": "학생회장", "ministry": "임원", "dept_ids": youth["id"]},
        {"name": "오찬양", "role": "worship", "username": "worship", "password_hash": pw, "active": "Y",
         "position": "학생", "ministry": "찬양팀", "dept_ids": youth["id"]},
    ])

    # 최근 8주 출석 (일부 학생은 연속 결석)
    sun = services.last_service_day()
    att = []
    long_absent = {students[1]["id"], students[5]["id"], students[9]["id"]}
    for w in range(8, -1, -1):
        d = (sun - timedelta(weeks=w)).isoformat()
        for s in students:
            if s["id"] in long_absent and w <= 2 + (s["id"] == students[9]["id"]) * 2:
                st = "결석"
            else:
                st = rnd.choices(["출석", "결석", "지각", "온라인"], [80, 10, 6, 4])[0]
            att.append({"date": d, "dept_id": youth["id"], "class_id": s["class_id"],
                        "student_id": s["id"], "status": st, "checked_by": "샘플"})
    store.insert_many("attendance", att)
    store.insert("visits", {"student_id": students[1]["id"], "date": (sun - timedelta(days=3)).isoformat(),
                            "method": "전화", "content": "통화 안 됨, 문자 남김", "excused": "N", "by": "이선생"})

    nc = store.insert("students", {"dept_id": youth["id"], "year": year, "class_id": classes[2]["id"], "name": "새친구민수",
                                   "gender": "남", "grade": "중2", "status": "새친구",
                                   "registered_at": (sun - timedelta(weeks=3)).isoformat()})
    store.insert("newcomers", {"student_id": nc["id"], "dept_id": youth["id"],
                               "first_visit": (sun - timedelta(weeks=3)).isoformat(),
                               "inviter": students[4]["name"], "stage": "정착중"})
    store.insert_many("attendance", [{"date": (sun - timedelta(weeks=w)).isoformat(), "dept_id": youth["id"],
                                      "class_id": classes[2]["id"], "student_id": nc["id"], "status": "출석"}
                                     for w in (3, 2, 0)])

    g1 = store.insert("groups", {"dept_id": youth["id"], "year": str(t.year), "name": "학생회 임원단", "kind": "임원"})
    g2 = store.insert("groups", {"dept_id": youth["id"], "year": str(t.year), "name": "찬양팀", "kind": "찬양팀"})
    store.insert_many("group_members", [
        {"group_id": g1["id"], "student_id": students[-1]["id"], "position": "회장"},
        {"group_id": g1["id"], "student_id": students[-3]["id"], "position": "부회장"},
        {"group_id": g1["id"], "student_id": students[-6]["id"], "position": "서기"},
        {"group_id": g2["id"], "student_id": students[-2]["id"], "position": "인도"},
        {"group_id": g2["id"], "student_id": students[-8]["id"], "position": "건반"},
    ])
    y = t.year
    store.insert_many("plans", [
        {"dept_id": youth["id"], "year": str(y), "date": f"{y}-01-04", "title": "신년 감사예배", "category": "예배"},
        {"dept_id": youth["id"], "year": str(y), "date": f"{y}-07-24", "end_date": f"{y}-07-26",
         "title": "여름 수련회", "category": "수련회", "description": "장소: OO수양관"},
        {"dept_id": youth["id"], "year": str(y), "date": f"{y}-12-24", "title": "성탄 발표회", "category": "행사"},
    ])
    items = store.insert_many("budget_items", [
        {"dept_id": youth["id"], "year": str(y), "category": "예배", "name": "예배 운영비", "amount": "1200000"},
        {"dept_id": youth["id"], "year": str(y), "category": "교육", "name": "교재·공과", "amount": "800000"},
        {"dept_id": youth["id"], "year": str(y), "category": "행사", "name": "여름 수련회", "amount": "5000000"},
        {"dept_id": youth["id"], "year": str(y), "category": "심방", "name": "심방·간식비", "amount": "1500000"},
    ])
    store.insert_many("expenses", [
        {"dept_id": youth["id"], "year": str(y), "date": f"{y}-03-10", "item_id": items[1]["id"],
         "title": "1학기 공과 구입", "amount": "320000", "participants": "", "content": "공과 40권",
         "status": "승인", "requested_by": "박부장", "approved_by": "김전도사"},
        {"dept_id": youth["id"], "year": str(y), "date": f"{y}-07-24", "item_id": items[2]["id"],
         "title": "수련회 숙소비", "amount": "2800000", "participants": "42", "content": "2박3일 숙박",
         "status": "승인", "requested_by": "정회계", "approved_by": "김전도사"},
        {"dept_id": youth["id"], "year": str(y), "date": sun.isoformat(), "item_id": items[3]["id"],
         "title": "중1 남자반 간식", "amount": "45000", "participants": "6", "content": "반모임 간식",
         "status": "요청", "requested_by": "이선생"},
    ])
    log.info("체험용 샘플 데이터 생성 완료")
