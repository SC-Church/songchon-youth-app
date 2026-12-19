"""로그인 사용자, 역할(권한), 부서/반 범위 확인."""
from collections import OrderedDict

from flask import session, has_request_context
from werkzeug.security import check_password_hash, generate_password_hash

from data import store

ROLES = OrderedDict([
    ("admin", "전도사(관리자)"),
    ("head", "부장집사"),
    ("teacher", "담당교사"),
    ("assistant", "부담임·보조교사"),
    ("accountant", "회계"),
    ("officer", "임원"),
    ("worship", "예배팀원"),
    ("viewer", "교역자 조회"),
])
FULL = {"admin", "head"}
ALL = set(ROLES)
MEMBER_ROLES = {"officer", "worship"}

PERMS = {
    "students": {"admin", "head", "teacher", "assistant", "viewer"},
    "students_edit": {"admin", "head", "teacher"},
    "attendance": {"admin", "head", "teacher", "assistant"},
    "attendance_view": {"admin", "head", "teacher", "assistant", "viewer"},
    "alerts": {"admin", "head", "teacher", "assistant", "viewer"},
    "newcomers": {"admin", "head", "teacher", "assistant", "viewer"},
    "classes_manage": FULL,
    "staff_view": {"admin", "head", "viewer"},
    "staff_manage": FULL,
    "officers": {"admin", "head", "teacher", "assistant", "officer", "viewer"},             # 임원팀 화면
    "worship": {"admin", "head", "teacher", "assistant", "officer", "worship", "viewer"},   # 예배팀 화면
    "groups_edit": FULL,      # 팀 만들기·구성원 관리 (모임·출석 입력은 can_run_group)
    "plans": ALL,
    "plans_edit": FULL,
    "docs": ALL,
    "docs_upload": {"admin", "head", "teacher", "accountant"},
    "budget": {"admin", "head", "accountant", "viewer", "teacher"},
    "budget_all": {"admin", "head", "accountant", "viewer"},
    "budget_edit": {"admin", "head", "accountant"},
    "budget_request": {"admin", "head", "accountant", "teacher"},
    "budget_approve": FULL,
    "stats": {"admin", "head", "teacher", "assistant", "viewer"},
    "admin": FULL,
    "audit": FULL,
    "report": FULL | {"accountant"},     # 예배보고서 화면 (회계는 헌금만)
    "report_edit": FULL,
    "offering_edit": FULL | {"accountant"},
    "sermons": ALL,
    "sermons_edit": FULL,
}


def hash_pw(pw):
    return generate_password_hash(pw)


def check_pw(hashed, pw):
    try:
        return bool(hashed) and check_password_hash(hashed, pw)
    except Exception:
        return False


def current_user():
    if not has_request_context():
        return None
    uid = session.get("uid")
    if not uid:
        return None
    u = store.get("staff", uid)
    if not u or u.get("active") == "N":
        return None
    return u


def has(user, perm):
    return bool(user) and user.get("role") in PERMS.get(perm, set())


def is_member_role(user):
    """임원·예배팀원 계정 (주로 학생): 연락처는 안 보이고, 자료실은 공유된 자료만"""
    return bool(user) and user.get("role") in MEMBER_ROLES


def is_full(user):
    return bool(user) and user.get("role") in FULL


def _split(v):
    return [x for x in (v or "").split(",") if x]


def allowed_dept_ids(user):
    depts = [d for d in store.all("departments") if d.get("active") != "N"]
    depts.sort(key=lambda d: (int(d.get("sort") or 0), d["name"]))
    mine = _split(user.get("dept_ids"))
    if not mine:
        if user.get("role") in FULL | {"viewer"}:
            return [d["id"] for d in depts]
        return []
    return [d["id"] for d in depts if d["id"] in mine]


def current_dept_id(user):
    ids = allowed_dept_ids(user)
    if not ids:
        return None
    d = session.get("dept_id") if has_request_context() else None
    return d if d in ids else ids[0]


# ---------------- 학년도 ----------------
def _today_year():
    import services
    return services.today().year


def class_years():
    return {c["year"] for c in store.all("classes") if (c.get("year") or "").isdigit()}


def default_year():
    """처음 보여줄 학년도: 설정의 '기본 학년도', 없으면 반이 만들어진 학년도 중 내년까지의 가장 최근 학년도"""
    y = store.setting("default_year")
    if valid_year(y):
        return str(y)
    t = _today_year()
    ys = [int(y) for y in class_years() if int(y) <= t + 1]
    return str(max(ys)) if ys else str(t)


def valid_year(y):
    y = str(y or "")
    return y.isdigit() and 2000 <= int(y) <= 2100


def current_year():
    y = session.get("year") if has_request_context() else None
    return str(y) if valid_year(y) else default_year()


def year_options():
    return sorted(class_years() | {str(_today_year()), current_year()}, reverse=True)


def staff_years(s):
    return [y for y in (s.get("years") or "").split(",") if y]


def in_year(s, year=None):
    """교사가 그 학년도 명단에 있는지 (years 를 비워두면 모든 학년도)"""
    ys = staff_years(s)
    return not ys or (year or current_year()) in ys


def my_class_ids(user):
    return set(_split(user.get("class_ids")))


def class_scope_all(user):
    """반 제한 없이 부서 전체를 보는 역할인지"""
    return user.get("role") in FULL | {"viewer"}


def year_classes(dept_id, year=None, include_inactive=True):
    """그 학년도·부서의 반 (순서대로)"""
    year = year or current_year()
    rows = [c for c in store.all("classes") if c.get("dept_id") == dept_id and c.get("year") == year
            and (include_inactive or c.get("active") != "N")]
    rows.sort(key=lambda c: (int(c.get("sort") or 0), c["name"]))
    return rows


def visible_classes(user, dept_id, include_inactive=False, year=None):
    year = year or current_year()
    rows = [c for c in store.all("classes") if c.get("dept_id") == dept_id and c.get("year") == year]
    if not include_inactive:
        rows = [c for c in rows if c.get("active") != "N"]
    if not class_scope_all(user):
        mine = my_class_ids(user)
        rows = [c for c in rows if c["id"] in mine]
    rows.sort(key=lambda c: (int(c.get("sort") or 0), c["name"]))
    return rows


def can_view_student(user, s):
    if not s or not has(user, "students"):
        return False
    if s.get("dept_id") not in allowed_dept_ids(user):
        return False
    if class_scope_all(user):
        return True
    return s.get("class_id") in my_class_ids(user)


def can_edit_student(user, s):
    if not has(user, "students_edit") or not can_view_student(user, s):
        return False
    return True


def can_attend_class(user, class_id):
    if not has(user, "attendance"):
        return False
    c = store.get("classes", class_id)
    if not c or c.get("dept_id") not in allowed_dept_ids(user):
        return False
    return is_full(user) or class_id in my_class_ids(user)


# ---------------- 임원팀·예배팀 ----------------
def group_team(g):
    """그룹이 나오는 화면(= 조회 권한 이름)"""
    return "officers" if (g or {}).get("kind") == "임원" else "worship"


def can_view_group(user, g):
    return bool(g) and has(user, group_team(g)) and g.get("dept_id") in allowed_dept_ids(user)


def can_run_group(user, g):
    """모임 계획·결과, 자료, 출석을 입력할 수 있는지:
    전도사·부장, 그 팀 계정(임원/예배팀원), 사역란(staff.ministry)에 그 팀이 적힌 사람, 그룹 구성원으로 등록된 교사"""
    if not can_view_group(user, g) or user.get("role") == "viewer":
        return False
    team = group_team(g)
    if is_full(user) or user.get("role") == {"officers": "officer", "worship": "worship"}[team]:
        return True
    words = ("임원",) if team == "officers" else ("예배팀", "찬양팀")
    if any(w in (user.get("ministry") or "") for w in words):
        return True
    return any(m.get("staff_id") == user["id"] for m in store.find("group_members", group_id=g["id"]))
