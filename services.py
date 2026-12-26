"""업무 로직: 감사기록, 출석, 결석 알림, 반 합치기/나누기, 진급, 통계."""
import base64
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config
from data import store
from data.base import now_str
from data.schema import PRESENT_STATUS


# ---------------- 공통 ----------------
def today():
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def last_service_day(d=None):
    d = d or today()
    wd = int(store.setting("attendance_weekday") or 6)
    return d - timedelta(days=(d.weekday() - wd) % 7)


def default_date(year):
    """학년도 화면의 기본 날짜: 올해(또는 12월에 준비하는 내년)면 최근 예배일, 지난 학년도면 그해 마지막 예배일"""
    y, t = int(year), today()
    if y == t.year or (y == t.year + 1 and t.month == 12):
        return last_service_day().isoformat()
    if y < t.year:
        return last_service_day(date(y, 12, 31)).isoformat()
    return last_service_day(date(y, 1, 7)).isoformat()


def year_range(dept_id, year):
    """통계 기본 기간: 그 학년도 반의 출석 기록 전체 (기록이 없으면 1월 1일 ~ 오늘/12월 31일)"""
    import auth
    cids = {c["id"] for c in auth.year_classes(dept_id, year)}
    dates = [r["date"] for r in store.all("attendance") if r["class_id"] in cids]
    start = min(dates + [f"{year}-01-01"])
    end = max(dates + [min(today().isoformat(), f"{year}-12-31")])
    return start, end if end > start else f"{year}-12-31"


def parse_date(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def digits(v):
    """전화번호 등에서 숫자만 (교사 로그인 아이디로 사용)"""
    return "".join(c for c in str(v or "") if c.isdigit())


def to_int(v, default=0):
    try:
        return int(float(str(v).replace(",", "").strip()))
    except Exception:
        return default


def won(v):
    return f"{to_int(v):,}원"


def audit(user, action, table="", record_id="", detail=""):
    try:
        store.insert("audit_log", {
            "ts": now_str(), "user": (user or {}).get("name", "-") + f"({(user or {}).get('username', '')})",
            "action": action, "table": table, "record_id": record_id, "detail": str(detail)[:500],
        })
    except Exception:
        pass


def class_name_map():
    return {c["id"]: c["name"] for c in store.all("classes")}


def staff_name_map():
    return {s["id"]: s["name"] for s in store.all("staff")}


def class_teachers(class_id):
    return [s for s in store.all("staff")
            if s.get("active") != "N" and class_id in (s.get("class_ids") or "").split(",")]


# ---------------- 파일 업로드 ----------------
def decode_upload(contents):
    """dcc.Upload 의 contents(data URL) -> (bytes, mimetype)"""
    header, b64 = contents.split(",", 1)
    mime = header.split(";")[0].replace("data:", "") or "application/octet-stream"
    return base64.b64decode(b64), mime


def shrink_image(content, max_side=1280, quality=82):
    """사진 용량 줄이기 (저장공간 절약)"""
    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(content))
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:  # 투명 배경(악보 등)은 흰색으로
            img = img.convert("RGBA")
            img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue(), "image/jpeg"
    except Exception:
        return content, None


def save_upload(contents, filename, kind, image=False, max_side=1280):
    content, mime = decode_upload(contents)
    if len(content) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"파일이 너무 큽니다 (최대 {config.MAX_UPLOAD_MB}MB)")
    if image or (mime or "").startswith("image/"):
        small, m2 = shrink_image(content, max_side)
        if m2:
            content, mime = small, m2
            filename = filename.rsplit(".", 1)[0] + ".jpg"
    return store.save_file(content, filename, mime, kind)


def save_image(contents, filename, kind, max_side=1600):
    """이미지로 읽히는 파일만 JPEG 로 바꿔 저장 (다른 형식은 거부)"""
    content, _ = decode_upload(contents)
    small, mime = shrink_image(content, max_side)
    if not mime:
        raise ValueError("이미지 파일만 올릴 수 있습니다 (JPG·PNG)")
    return store.save_file(small, filename, mime, kind)


# ---------------- 출석 ----------------
def attendance_on(date_str, class_id=None, dept_id=None):
    rows = store.find("attendance", date=date_str)
    if class_id:
        rows = [r for r in rows if r["class_id"] == class_id]
    if dept_id:
        rows = [r for r in rows if r["dept_id"] == dept_id]
    return rows


def attendance_dates(dept_id, year):
    """그 학년도 반에 출석 기록이 있는 날짜 (오름차순)"""
    import auth
    cids = {c["id"] for c in auth.year_classes(dept_id, year)}
    return sorted({r["date"] for r in store.all("attendance") if r["class_id"] in cids})


def attendance_grid(student_ids, dates):
    """출석표용: {(학생 id, 날짜): 출석 기록}"""
    dates = set(dates)
    return {(r["student_id"], r["date"]): r for r in store.all("attendance")
            if r["student_id"] in student_ids and r["date"] in dates}


def save_attendance(user, date_str, dept_id, class_id, marks):
    """marks: {student_id: (status, reason)} — 같은 날짜 기록이 있으면 수정, 없으면 추가"""
    existing = {r["student_id"]: r for r in store.find("attendance", date=date_str)}
    ts = now_str()
    ins, upd = [], []
    for sid, (status, reason) in marks.items():
        if not status:
            continue
        r = existing.get(sid)
        if r:
            if r["status"] != status or r["reason"] != (reason or "") or r["class_id"] != class_id:
                upd.append((r["id"], {"status": status, "reason": reason or "", "class_id": class_id,
                                      "checked_by": user["name"], "updated_at": ts}))
        else:
            ins.append({"date": date_str, "dept_id": dept_id, "class_id": class_id, "student_id": sid,
                        "status": status, "reason": reason or "", "checked_by": user["name"],
                        "updated_at": ts})
    store.insert_many("attendance", ins)
    store.update_many("attendance", upd)
    audit(user, "출석저장", "attendance", class_id, f"{date_str} 신규 {len(ins)} 수정 {len(upd)}")
    return len(ins), len(upd)


def absence_info(student_ids=None):
    """학생별 연속 결석 정보 계산.

    - 최근 기록부터 거꾸로 '사유 없는 결석'이 이어진 횟수를 셉니다.
    - 결석에 사유가 적혀 있거나, 연속 결석 기간 중 '특이사항 확인(사유 있음)' 심방 기록이 있으면
      알림에서 제외(확인됨)합니다.
    """
    by_student = defaultdict(list)
    for r in store.all("attendance"):
        if student_ids is None or r["student_id"] in student_ids:
            by_student[r["student_id"]].append(r)
    visits = defaultdict(list)
    for v in store.all("visits"):
        visits[v["student_id"]].append(v)
    info = {}
    for sid, rows in by_student.items():
        rows.sort(key=lambda r: r["date"], reverse=True)
        streak = []
        for r in rows:
            if r["status"] == "결석" and not (r.get("reason") or "").strip():
                streak.append(r["date"])
            else:
                break
        last_present = next((r["date"] for r in rows if r["status"] in PRESENT_STATUS), "")
        vs = sorted(visits.get(sid, []), key=lambda v: v["date"], reverse=True)
        excused = False
        visits_in_streak = []
        if streak:
            start = parse_date(streak[-1]) - timedelta(days=6)
            visits_in_streak = [v for v in vs if (parse_date(v["date"]) or date.min) >= start]
            excused = any(v.get("excused") == "Y" for v in visits_in_streak)
        info[sid] = {
            "streak": len(streak), "since": streak[-1] if streak else "",
            "last_present": last_present, "excused": excused,
            "visit_count": len(visits_in_streak),
            "last_visit": vs[0]["date"] if vs else "",
        }
    return info


def absence_alerts(students):
    """알림 대상 학생 목록 (students: 볼 수 있는 학생 행 목록)"""
    th = to_int(store.setting("absence_alert_weeks"), 2)
    esc = to_int(store.setting("absence_escalate_weeks"), 4)
    ids = {s["id"] for s in students if s.get("status") in ("재적", "새친구", "")}
    info = absence_info(ids)
    out = []
    for s in students:
        i = info.get(s["id"])
        if not i or s["id"] not in ids or i["streak"] < th or i["excused"]:
            continue
        level = "교역자 보고" if i["streak"] >= esc else "담당교사 확인"
        out.append({**i, "student": s, "level": level})
    out.sort(key=lambda a: -a["streak"])
    return out


def weekly_summary(dept_id, class_ids=None, weeks=12):
    """최근 N주 날짜별 출석 인원/기록 인원"""
    rows = [r for r in store.all("attendance") if r["dept_id"] == dept_id
            and (class_ids is None or r["class_id"] in class_ids)]
    dates = sorted({r["date"] for r in rows}, reverse=True)[:weeks]
    out = []
    for d in sorted(dates):
        day = [r for r in rows if r["date"] == d]
        present = sum(1 for r in day if r["status"] in PRESENT_STATUS)
        out.append({"date": d, "present": present, "total": len(day)})
    return out


def class_stats(dept_id, start, end, class_ids=None):
    rows = [r for r in store.all("attendance") if r["dept_id"] == dept_id and start <= r["date"] <= end
            and (class_ids is None or r["class_id"] in class_ids)]
    res = defaultdict(lambda: {"present": 0, "total": 0, "dates": set()})
    for r in rows:
        x = res[r["class_id"]]
        x["total"] += 1
        x["dates"].add(r["date"])
        if r["status"] in PRESENT_STATUS:
            x["present"] += 1
    return res


def student_stats(student_ids, start, end):
    res = defaultdict(lambda: defaultdict(int))
    for r in store.all("attendance"):
        if r["student_id"] in student_ids and start <= r["date"] <= end:
            res[r["student_id"]][r["status"]] += 1
            res[r["student_id"]]["total"] += 1
    return res


# ---------------- 임원팀·예배팀 모임 ----------------
def group_people(g, date_str=None):
    """그룹 구성원 [{key, kind, person, position, member_id}]. key = 's:학생id' 또는 't:교사id'

    date_str 을 주면 그날 출석 대상: 졸업·이동한 학생과 중지된 교사는 빼고, 그날 기록이 있는 사람은
    지금 구성원이 아니어도 넣음 (member_id 가 빈 값)
    """
    students = {s["id"]: s for s in store.find("students", dept_id=g["dept_id"])}
    staff = {s["id"]: s for s in store.all("staff")}

    def entry(r, position="", member_id=""):
        kind, pid = ("s", r["student_id"]) if r.get("student_id") else ("t", r.get("staff_id"))
        return {"key": f"{kind}:{pid}", "kind": kind, "person": (students if kind == "s" else staff).get(pid) or {},
                "position": position, "member_id": member_id}

    out = [entry(m, m.get("position", ""), m["id"]) for m in store.find("group_members", group_id=g["id"])]
    if date_str is None:
        return out
    recs = team_attendance_on(g["id"], date_str)
    uniq = {}
    for p in out:
        x = p["person"]
        if p["key"] in recs or (x and x.get("status") not in ("졸업", "이동") and x.get("active") != "N"):
            uniq.setdefault(p["key"], p)
    for k, r in recs.items():
        uniq.setdefault(k, entry(r))
    return list(uniq.values())


def person_key(r):
    return "s:" + r["student_id"] if r.get("student_id") else "t:" + (r.get("staff_id") or "")


def team_attendance_on(group_id, date_str):
    return {person_key(r): r for r in store.find("team_attendance", group_id=group_id, date=date_str)}


def save_team_attendance(user, g, date_str, marks):
    """marks: {key: (status, reason)} — 화면에 있던 사람 중 구성원(또는 그날 기록이 있는 사람)만 저장"""
    allowed = {p["key"] for p in group_people(g, date_str)}
    old = team_attendance_on(g["id"], date_str)
    ts = now_str()
    ins, upd = [], []
    for key, (status, reason) in marks.items():
        if not status or key not in allowed:
            continue
        ch = {"status": status, "reason": (reason or "").strip()}
        r = old.get(key)
        if r:
            if any(r[k] != v for k, v in ch.items()):
                upd.append((r["id"], {**ch, "checked_by": user["name"], "updated_at": ts}))
        else:
            kind, pid = key.split(":", 1)
            ins.append({"group_id": g["id"], "date": date_str, "student_id" if kind == "s" else "staff_id": pid,
                        **ch, "checked_by": user["name"], "updated_at": ts})
    store.insert_many("team_attendance", ins)
    store.update_many("team_attendance", upd)
    audit(user, "팀출석저장", "team_attendance", g["id"], f"{g['name']} {date_str} 신규 {len(ins)} 수정 {len(upd)}")
    return len(ins), len(upd)


def team_meeting(group_id, date_str):
    rows = store.find("team_meetings", group_id=group_id, date=date_str)
    return rows[0] if rows else None


def save_team_meeting(user, g, date_str, changes):
    changes = {**changes, "updated_by": user["name"], "updated_at": now_str()}
    m = team_meeting(g["id"], date_str)
    if m:
        store.update("team_meetings", m["id"], changes)
    else:
        store.insert("team_meetings", {"group_id": g["id"], "date": date_str, **changes})
    audit(user, "팀모임저장", "team_meetings", g["id"], f"{g['name']} {date_str}")


def team_dates(group_id):
    """모임 내용·자료·출석 중 하나라도 있는 날짜 (최근 날짜부터)"""
    return sorted({r["date"] for t in ("team_meetings", "team_files", "team_attendance")
                   for r in store.find(t, group_id=group_id)}, reverse=True)


def delete_team_meeting(user, g, date_str):
    """그날 모임의 내용·자료 파일·출석을 모두 삭제"""
    for f in store.find("team_files", group_id=g["id"], date=date_str):
        store.delete_file(f["file_id"])
    for t in ("team_files", "team_attendance", "team_meetings"):
        store.delete_many(t, [r["id"] for r in store.find(t, group_id=g["id"], date=date_str)])
    audit(user, "팀모임삭제", "team_meetings", g["id"], f"{g['name']} {date_str}")


# ---------------- 반 이동 / 합치기 / 나누기 / 진급 ----------------
def move_students(user, student_ids, to_class_id, reason, move_attendance=False, to_dept_id=None):
    if not student_ids:
        return 0
    to_class = store.get("classes", to_class_id) if to_class_id else None
    dept_id = to_dept_id or (to_class or {}).get("dept_id")
    d = today().isoformat()
    hist, upd, att_upd = [], [], []
    att_all = store.all("attendance") if move_attendance else []
    for sid in student_ids:
        s = store.get("students", sid)
        if not s:
            continue
        hist.append({"student_id": sid, "from_class_id": s["class_id"], "to_class_id": to_class_id or "",
                     "date": d, "reason": reason, "moved_attendance": "Y" if move_attendance else "N",
                     "by": user["name"]})
        ch = {"class_id": to_class_id or "", "updated_at": now_str()}
        if dept_id:
            ch["dept_id"] = dept_id
        upd.append((sid, ch))
        if move_attendance and to_class_id:
            att_upd += [(r["id"], {"class_id": to_class_id}) for r in att_all
                        if r["student_id"] == sid and r["class_id"] == s["class_id"]]
    store.update_many("students", upd)
    store.insert_many("class_history", hist)
    if att_upd:
        store.update_many("attendance", att_upd)
    audit(user, "반이동", "students", to_class_id, f"{len(upd)}명 · {reason} · 출석이동 {len(att_upd)}건")
    return len(upd)


def merge_classes(user, src_id, dst_id, move_attendance=True):
    src = store.get("classes", src_id)
    dst = store.get("classes", dst_id)
    ids = [s["id"] for s in store.find("students", class_id=src_id)]
    n = move_students(user, ids, dst_id, f"반 합치기: {src['name']} → {dst['name']}", move_attendance)
    store.update("classes", src_id, {"active": "N", "merged_into": dst_id})
    # 담당교사 배정도 함께 이동
    upd = []
    for t in class_teachers(src_id):
        cl = [c for c in t["class_ids"].split(",") if c and c != src_id]
        if dst_id not in cl:
            cl.append(dst_id)
        upd.append((t["id"], {"class_ids": ",".join(cl)}))
    store.update_many("staff", upd)
    audit(user, "반합치기", "classes", dst_id, f"{src['name']} → {dst['name']} ({n}명)")
    return n


def promote(user, mapping, move_attendance=False):
    """mapping: {원래반id: 대상반id | 'GRADUATE' | ''}  — 각 반 학생을 한 번에 이동"""
    total = 0
    # 먼저 이동 대상 학생 목록을 확정한 뒤 이동해야 연쇄 이동(중1→중2→중3)이 생기지 않음
    plan = {cid: [s["id"] for s in store.find("students", class_id=cid)
                  if s.get("status") in ("재적", "새친구", "휴면", "")]
            for cid in mapping}
    for cid, target in mapping.items():
        ids = plan[cid]
        if not target or not ids:
            continue
        if target == "GRADUATE":
            d = today().isoformat()
            store.update_many("students", [(i, {"status": "졸업", "left_at": d}) for i in ids])
            audit(user, "졸업처리", "students", cid, f"{len(ids)}명")
            total += len(ids)
        else:
            total += move_students(user, ids, target, "일괄 진급", move_attendance)
    return total


def purge_expired(user):
    """졸업/이동 후 보관기간이 지난 학생 개인정보 파기(이름 외 정보 삭제) — 지난 학년도 기록도 함께"""
    years = to_int(store.setting("retention_years"), 3)
    limit = today() - timedelta(days=365 * years)
    targets, seen = [], set()
    for s in store.all("students"):
        if s.get("status") in ("졸업", "이동") and s.get("left_at"):
            d = parse_date(s["left_at"])
            if d and d < limit:
                others = [r for _, r in linked_students(s)]
                if any(r.get("year", "") > s.get("year", "") for r in others):
                    continue  # 정보를 같이 쓰므로 가장 최근 학년도 기록을 기준으로 판단
                for x in [s] + others:
                    if x["id"] not in seen:
                        seen.add(x["id"])
                        if x.get("phone") != "(파기됨)":
                            targets.append(x)
    clear = ["phone", "birth", "school", "father_name", "father_phone", "mother_name",
             "mother_phone", "address", "note"]
    upd = []
    for s in targets:
        delete_photo_if_unused(s.get("photo_file_id"), seen)
        ch = {c: "" for c in clear}
        ch.update({"phone": "(파기됨)", "photo_file_id": ""})
        upd.append((s["id"], ch))
    store.update_many("students", upd)
    store.delete_many("staff", [a["id"] for a in student_accounts(s["id"] for s in targets)])
    if upd:
        audit(user, "개인정보파기", "students", "", f"{len(upd)}명")
    return len(upd)


def delete_photo_if_unused(file_id, exclude_ids=()):
    """학년도마다 학생 줄이 따로 있어 사진을 같이 쓰므로, 다른 학년도 기록이 안 쓸 때만 지움"""
    if not file_id:
        return
    if any(s.get("photo_file_id") == file_id and s["id"] not in exclude_ids for s in store.all("students")):
        return
    try:
        store.delete_file(file_id)
    except Exception:
        pass


def linked_students(s):
    """같은 학생의 다른 학년도 기록 [(학년도, 학생행)] — prev_id 로 이어짐"""
    rows = store.all("students")
    by_id = {r["id"]: r for r in rows}
    nxt = {}
    for r in rows:
        if r.get("prev_id"):
            nxt.setdefault(r["prev_id"], []).append(r)
    out, seen, stack = [], {s["id"]}, [s]
    while stack:
        x = stack.pop()
        for y in [by_id.get(x.get("prev_id"))] + nxt.get(x["id"], []):
            if y and y["id"] not in seen:
                seen.add(y["id"])
                out.append(y)
                stack.append(y)
    return sorted(((r.get("year", ""), r) for r in out), key=lambda x: x[0])


# 학년도가 바뀌어도 같은 학생이면 똑같이 유지하는 정보.
# 나머지(학년도·반·학년·상태·부서·left_at)는 학년도마다 따로 관리
SHARED_FIELDS = ["name", "gender", "birth", "phone", "school", "father_name", "father_phone",
                 "mother_name", "mother_phone", "address", "photo_file_id", "baptism",
                 "consent_privacy", "consent_photo", "consent_date", "consent_guardian",
                 "note", "registered_at"]
CONSENT_FIELDS = ["consent_privacy", "consent_photo", "consent_date", "consent_guardian"]


def update_student(sid, changes):
    """학생 정보 수정. 바뀐 공통 정보(사진·연락처 등)는 다른 학년도의 같은 학생에게도 반영"""
    s = store.get("students", sid)
    if not s:
        return
    shared = {k: v for k, v in changes.items() if k in SHARED_FIELDS and str(v or "") != s.get(k, "")}
    others = [r for _, r in linked_students(s)] if shared else []
    if others:
        shared["updated_at"] = now_str()
    store.update_many("students", [(sid, changes)] + [(r["id"], shared) for r in others])
    if "photo_file_id" in shared:
        for fid in {r.get("photo_file_id") for r in [s] + others}:
            delete_photo_if_unused(fid)
    _sync_account(s, shared, {s["id"]} | {r["id"] for r in others})


def _sync_account(old, changes, ids):
    """학생 정보가 바뀌면 로그인 계정에도 반영. 아이디가 전화번호면 새 번호로 바꿈"""
    ch = {k: changes[k] for k in ("name", "phone", "birth", "address") if k in changes}
    if not ch:
        return
    accounts = store.all("staff")
    for a in accounts:
        if a.get("student_id") not in ids:
            continue
        new = digits(ch.get("phone"))
        up = dict(ch)
        if new and a.get("username") == digits(old.get("phone")) and \
                not any(x.get("username") == new and x["id"] != a["id"] for x in accounts):
            up["username"] = new
        store.update("staff", a["id"], up)


def person_ids(sid):
    """같은 학생의 모든 학년도 id"""
    s = store.get("students", sid)
    return {sid} | ({r["id"] for _, r in linked_students(s)} if s else set())


def latest_student(sid):
    """같은 학생의 가장 최근 학년도 기록"""
    s = store.get("students", sid)
    return max([s] + [r for _, r in linked_students(s)], key=lambda r: r.get("year", "")) if s else None


def student_accounts(ids):
    ids = set(ids)
    return [a for a in store.all("staff") if a.get("student_id") and a["student_id"] in ids]


AUTO_STOP = "[팀에서 빠져 자동 중지]"  # staff.note 에 남김


def create_team_accounts(user, g):
    """팀 구성원 학생들의 로그인 계정 만들기 (아이디 = 전화번호, 처음 비밀번호 = INITIAL_PASSWORD).

    이미 있는 계정은 비밀번호를 그대로 둠. 팀에서 빠져 자동 중지된 계정은 다시 사용으로 바꾸고,
    전도사·부장집사가 직접 중지한 계정은 전도사·부장집사가 누를 때만 다시 켬.
    반환: {"made": [이름], "no_phone": [이름], "clash": [이름], "stopped": [이름]}
    """
    import auth
    import config
    out = {"made": [], "no_phone": [], "clash": [], "stopped": []}
    role = {"officers": "officer", "worship": "worship"}[auth.group_team(g)]
    for p in group_people(g):
        if p["kind"] != "s" or not p["person"]:
            continue
        s = latest_student(p["person"]["id"])
        if s.get("status") in ("졸업", "이동"):
            continue
        phone = digits(s.get("phone"))
        have = student_accounts(person_ids(s["id"]))
        same_id = next((a for a in store.all("staff") if phone and a.get("username") == phone), None)
        if not have and same_id and same_id.get("role") in auth.MEMBER_ROLES and same_id["name"] == s["name"] \
                and not latest_student(same_id.get("student_id")):
            store.update("staff", same_id["id"], {"student_id": s["id"]})  # 직접 만들어 둔 학생 계정
            have = [{**same_id, "student_id": s["id"]}]
        if have:
            a = have[0]
            ys = auth.staff_years(a)
            ch = {}
            if a.get("active") == "N" and not auth.is_full(user) and AUTO_STOP not in a.get("note", ""):
                out["stopped"].append(s["name"])
            elif a.get("active") == "N":
                ch.update({"active": "Y", "note": a.get("note", "").replace(AUTO_STOP, "").strip()})
                out["made"].append(s["name"])
            if ys and g["year"] not in ys:
                ch["years"] = ",".join(sorted(ys + [g["year"]]))
            if ch:
                store.update("staff", a["id"], ch)
            continue
        if not phone:
            out["no_phone"].append(s["name"])
            continue
        if same_id:
            out["clash"].append(s["name"])
            continue
        store.insert("staff", {"student_id": s["id"], "name": s["name"], "phone": s["phone"], "birth": s.get("birth"),
                               "address": s.get("address"), "position": p["position"] or "학생", "ministry": g["name"],
                               "role": role, "dept_ids": g["dept_id"], "years": g["year"], "active": "Y",
                               "username": phone, "password_hash": auth.hash_pw(config.INITIAL_PASSWORD)})
        out["made"].append(s["name"])
    audit(user, "학생계정생성", "staff", g["id"], f"{g['name']} {len(out['made'])}명")
    return out


def copy_groups(user, dept_id, team, src, dst):
    """지난 학년도(src) 팀과 구성원을 새 학년도(dst)로 가져오기. 모임·자료·출석은 가져오지 않음.

    학생은 새 학년도 명단에 있는 사람만 (졸업·이동 제외), 교사는 새 학년도에 섬기는 사람만.
    같은 이름의 팀이 이미 있으면 빠진 구성원만 채우므로 여러 번 눌러도 중복되지 않음.
    """
    import auth
    dst_groups = {g["name"]: g for g in store.find("groups", dept_id=dept_id, year=dst)}
    out = {"groups": 0, "members": 0, "skipped": []}
    ins = []
    for g in store.find("groups", dept_id=dept_id, year=src):
        if auth.group_team(g) != team:
            continue
        new = dst_groups.get(g["name"])
        if new and auth.group_team(new) != team:
            continue
        if not new:
            new = store.insert("groups", {"dept_id": dept_id, "year": dst, "name": g["name"], "kind": g["kind"],
                                          "note": g.get("note", "")})
            out["groups"] += 1
        have = {p["key"] for p in group_people(new)}
        for p in group_people(g):
            x = p["person"]
            if p["kind"] == "s":
                rows = ([x] + [r for _, r in linked_students(x)]) if x else []
                x = next((r for r in rows if r.get("year") == dst and r.get("status") not in ("졸업", "이동")), None)
                keys = {"s:" + r["id"] for r in rows}
            else:
                keys = {p["key"]}
                if x and (x.get("active") == "N" or not auth.in_year(x, dst)):
                    x = None
            if keys & have:
                continue
            if not x:
                out["skipped"].append(p["person"].get("name", "(삭제됨)"))
                continue
            have.add(f"{p['kind']}:{x['id']}")
            ins.append({"group_id": new["id"], "student_id" if p["kind"] == "s" else "staff_id": x["id"],
                        "position": p["position"]})
            if p["kind"] == "s":  # 로그인 계정도 새 학년도 명단에 나오게
                for a in student_accounts(r["id"] for r in rows):
                    ys = auth.staff_years(a)
                    if ys and dst not in ys:
                        store.update("staff", a["id"], {"years": ",".join(sorted(ys + [dst]))})
    store.insert_many("group_members", ins)
    out["members"] = len(ins)
    audit(user, "팀가져오기", "groups", dept_id, f"{src}→{dst} {team} 팀 {out['groups']} 구성원 {len(ins)}")
    return out


def group_record_counts(gid):
    return {k: len(store.find(t, group_id=gid)) for k, t in
            (("구성원", "group_members"), ("모임", "team_meetings"), ("자료", "team_files"), ("출석", "team_attendance"))}


def delete_group(user, g):
    """팀과 그 팀의 구성원·모임·자료·출석을 모두 삭제. 다른 팀이 없는 학생의 로그인은 중지"""
    for f in store.find("team_files", group_id=g["id"]):
        store.delete_file(f["file_id"])
    students = [m["student_id"] for m in store.find("group_members", group_id=g["id"]) if m.get("student_id")]
    counts = group_record_counts(g["id"])
    for t in ("team_files", "team_attendance", "team_meetings", "group_members"):
        store.delete_many(t, [r["id"] for r in store.find(t, group_id=g["id"])])
    store.delete("groups", g["id"])
    for sid in students:
        close_account_if_no_team(sid)
    audit(user, "팀삭제", "groups", g["id"],
          f"{g.get('year')} {g['name']} " + " ".join(f"{k} {n}" for k, n in counts.items()))


def close_account_if_no_team(student_id):
    """모든 팀에서 빠진 학생의 계정은 사용 중지"""
    import auth
    for a in student_accounts(person_ids(student_id)):
        if a.get("active") != "N" and auth.is_member_role(a) and not auth.member_groups(a):
            store.update("staff", a["id"], {"active": "N", "note": f"{a.get('note', '')} {AUTO_STOP}".strip()})


def merge_shared(rows):
    """같은 학생의 학년도별 줄 → 합친 공통 정보. 최근 학년도 값을 쓰고 빈칸은 다른 학년도 값으로 채움"""
    rows = sorted(rows, key=lambda r: r.get("year", ""), reverse=True)
    out = {k: next((r[k] for r in rows if r.get(k)), "") for k in SHARED_FIELDS}
    out["registered_at"] = min((r["registered_at"] for r in rows if r.get("registered_at")), default="")
    # 동의 항목은 한 묶음: 동의한 기록이 있는 가장 최근 학년도의 것
    agreed = next((r for r in rows if "Y" in (r.get("consent_privacy"), r.get("consent_photo"))), None)
    if agreed:
        out.update({k: agreed.get(k, "") for k in CONSENT_FIELDS})
    notes = []  # 참고사항은 서로 다르면 모두 남김
    for r in rows:
        n = (r.get("note") or "").strip()
        if n and not any(n in x for x in notes):
            notes = [x for x in notes if x not in n] + [n]
    out["note"] = " / ".join(notes)
    return out


def plan_student_links(dept_id=None, sync_all=False):
    """저장하지 않고 계획만: ({학생id: 이어 줄 지난 학년도 학생id}, {학생id: 바꿀 값})

    이름이 같고 생년월일 또는 전화번호가 같은 학생이 앞 학년도에 한 명뿐일 때 잇는다.
    비교할 정보가 비어 있으면, 바로 앞 학년도의 한 학년 아래에 같은 이름이 서로 한 명뿐일 때만 잇는다.
    sync_all 이면 이미 이어진 학생의 서로 다른 정보도 맞춘다.
    """
    rows = {s["id"]: s for s in store.all("students") if not dept_id or s.get("dept_id") == dept_id}
    links = {}
    claimed = {s["prev_id"] for s in rows.values() if s.get("prev_id") in rows}

    def same(a, b):
        if a.get("dept_id") != b.get("dept_id") or a["name"].strip() != b["name"].strip():
            return False
        if any(a.get(k) and b.get(k) and a[k] != b[k] for k in ("birth", "gender")):
            return False
        return bool(a.get("birth") and a["birth"] == b.get("birth")) or \
            bool(digits(a.get("phone")) and digits(a["phone"]) == digits(b.get("phone")))

    class_grade = {c["id"]: c.get("grade", "") for c in store.all("classes")}
    names = {}
    for s in rows.values():
        names.setdefault((s.get("dept_id"), s.get("year"), s.get("name", "").strip()), []).append(s)

    def grade(s):
        return class_grade.get(s.get("class_id")) or s.get("grade", "")

    def promoted_from(s):
        """정보가 비어 있는 학생: 이름·성별이 같고 정확히 한 학년 진급한 지난 학년도 학생"""
        def of(year):
            return names.get((s.get("dept_id"), str(year), s["name"].strip()), [])
        prev = of(to_int(s.get("year")) - 1)
        if len(prev) != 1 or len(of(s.get("year"))) != 1:
            return []
        p = prev[0]
        if grade(p) not in GRADE_ORDER or next_grade(grade(p)) != grade(s):
            return []
        if any(p.get(k) and s.get(k) and p[k] != s[k] for k in ("birth", "gender")) or \
                (digits(p.get("phone")) and digits(s.get("phone"))):
            return []  # 전화번호가 둘 다 있는데 same() 이 아니면 다른 사람일 수 있음
        return [p]

    for s in sorted(rows.values(), key=lambda r: r.get("year", "")):
        if s.get("prev_id") in rows or not s.get("name", "").strip():
            continue
        cand = [r for r in rows.values() if r.get("year", "") < s.get("year", "") and same(s, r)]
        last = max((r["year"] for r in cand), default="")
        cand = [r for r in cand if r["year"] == last] or promoted_from(s)
        twins = [r for r in rows.values() if r.get("year") == s.get("year") and same(s, r)]
        if len(cand) == 1 and len(twins) <= 1 and cand[0]["id"] not in claimed:
            links[s["id"]] = cand[0]["id"]
            claimed.add(cand[0]["id"])

    def root(sid):
        seen = set()
        while sid not in seen:
            seen.add(sid)
            prev = links.get(sid) or rows[sid].get("prev_id")
            if prev not in rows:
                break
            sid = prev
        return sid

    people = {}
    for sid in rows:
        people.setdefault(root(sid), []).append(rows[sid])
    changes = {sid: {"prev_id": prev} for sid, prev in links.items()}
    for group in people.values():
        if len(group) < 2 or not (sync_all or any(r["id"] in links for r in group)):
            continue
        if any(r.get("phone") == "(파기됨)" for r in group):
            continue
        merged = merge_shared(group)
        for r in group:
            diff = {k: v for k, v in merged.items() if v != r.get(k, "")}
            if diff:
                changes.setdefault(r["id"], {}).update(diff)
    return links, changes


def link_students(dept_id=None, sync_all=False):
    """다른 학년도의 같은 학생을 찾아 잇고 사진·개인정보를 맞춤. 새로 이은 학생 수를 반환"""
    links, changes = plan_student_links(dept_id, sync_all)
    if not changes:
        return 0
    old = {store.get("students", sid).get("photo_file_id") for sid, ch in changes.items() if "photo_file_id" in ch}
    store.update_many("students", [(sid, {**ch, "updated_at": now_str()}) for sid, ch in changes.items()])
    for fid in old:
        delete_photo_if_unused(fid)
    return len(links)


# ---------------- 새 학년도 ----------------
GRADE_ORDER = ["초1", "초2", "초3", "초4", "초5", "초6", "중1", "중2", "중3", "고1", "고2", "고3"]


def next_grade(g):
    """'중3' → '고1', '고3' → None(졸업), 모르는 학년은 그대로"""
    if g not in GRADE_ORDER:
        return g
    i = GRADE_ORDER.index(g)
    return GRADE_ORDER[i + 1] if i + 1 < len(GRADE_ORDER) else None


COPY_SKIP = {"id", "year", "prev_id", "class_id", "created_at", "updated_at"}


def start_year(user, dept_id, src, dst, promote=True, carry_staff=True):
    """지난 학년도(src)의 반·학생·교사 명단을 새 학년도(dst)로 가져오기.

    - 반: 같은 이름의 반을 새 학년도에 만듦 (이미 있으면 그대로 씀)
    - 학생: promote 면 한 학년 올려 해당 학년 반에 넣고, 마지막 학년(고3 등)은 지난 학년도에서 졸업 처리.
      이미 가져온 학생은 건너뜀 (여러 번 눌러도 중복 없음)
    - 교사: carry_staff 면 지난 학년도 교사를 새 학년도 명단에 넣고 같은 이름의 반 담당을 이어감
    """
    import auth
    link_students(dept_id)  # 새 학년도에 직접 등록해 둔 학생이 두 번 생기지 않도록 먼저 이음
    src_classes = auth.year_classes(dept_id, src, include_inactive=False)
    dst_classes = auth.year_classes(dept_id, dst)
    by_name = {c["name"]: c for c in dst_classes}
    new_classes = []
    for c in src_classes:
        if c["name"] not in by_name:
            nc = {k: c.get(k, "") for k in ("dept_id", "name", "grade", "gender", "sort", "note")}
            nc.update({"year": dst, "active": "Y"})
            new_classes.append(nc)
    new_classes = store.insert_many("classes", new_classes) or []
    for c in new_classes:
        by_name[c["name"]] = c
    dst_all = list(by_name.values())
    cmap = {c["id"]: by_name[c["name"]]["id"] for c in src_classes}

    def target(c):
        """(새 반 id, 새 학년) — 새 반 id 가 None 이면 졸업"""
        if not c:
            return "", None
        g = c.get("grade", "")
        g2 = next_grade(g) if promote else g
        if g2 is None:
            return None, None
        if g2 == g:
            return cmap.get(c["id"], ""), g
        hit = by_name.get(c["name"].replace(g, g2, 1)) or next(
            (x for x in dst_all if x.get("grade") == g2 and x.get("gender") == c.get("gender")), None)
        return (hit or {}).get("id", ""), g2

    src_cls = {c["id"]: c for c in auth.year_classes(dept_id, src)}
    done = {s.get("prev_id") for s in year_students(dept_id, dst)}
    ins, grads = [], []
    for s in year_students(dept_id, src):
        if s.get("status") in ("졸업", "이동") or s["id"] in done:
            continue
        c = src_cls.get(s.get("class_id"))
        cid, g2 = target(c)
        if cid is None:
            grads.append(s["id"])
            continue
        row = {k: v for k, v in s.items() if k not in COPY_SKIP}
        row.update({"year": dst, "prev_id": s["id"], "class_id": cid, "updated_at": now_str()})
        if promote and s.get("grade") in GRADE_ORDER:
            row["grade"] = next_grade(s["grade"]) or s["grade"]
        elif g2 and not s.get("grade"):
            row["grade"] = g2
        if row.get("status") == "새친구":
            row["status"] = "재적"
        ins.append(row)
    store.insert_many("students", ins)
    if grads:
        store.update_many("students", [(i, {"status": "졸업", "left_at": today().isoformat()}) for i in grads])
    n_staff = 0
    if carry_staff:
        upd = []
        for s in store.all("staff"):
            ds = [d for d in (s.get("dept_ids") or "").split(",") if d]
            ys = auth.staff_years(s)
            if s.get("active") == "N" or (ds and dept_id not in ds) or not ys or src not in ys:
                continue
            cl = [x for x in (s.get("class_ids") or "").split(",") if x]
            add = [cmap[x] for x in cl if x in cmap and cmap[x] not in cl]
            ch = {}
            if dst not in ys:
                ch["years"] = ",".join(sorted(ys + [dst]))
            if add:
                ch["class_ids"] = ",".join(cl + add)
            if ch:
                upd.append((s["id"], ch))
                n_staff += 1
        store.update_many("staff", upd)
    audit(user, "새학년도", "classes", dept_id,
          f"{src}→{dst} 반 {len(new_classes)} 학생 {len(ins)} 졸업 {len(grads)} 교사 {n_staff}")
    return {"classes": len(new_classes), "students": len(ins), "graduated": len(grads), "staff": n_staff}


# ---------------- 새친구 ----------------
def newcomer_progress(nc):
    weeks = to_int(store.setting("newcomer_settle_weeks"), 8)
    need = to_int(store.setting("newcomer_settle_count"), 4)
    start = parse_date(nc.get("first_visit")) or today()
    end = start + timedelta(weeks=weeks)
    att = [r for r in store.find("attendance", student_id=nc["student_id"])
           if start.isoformat() <= r["date"] <= end.isoformat() and r["status"] in PRESENT_STATUS]
    elapsed = max(0, min(weeks, (today() - start).days // 7 + 1))
    return {"count": len(att), "need": need, "weeks": weeks, "elapsed": elapsed,
            "settled": len(att) >= need, "end": end.isoformat()}


def upcoming_birthdays(students, days=7):
    t = today()
    out = []
    for s in students:
        b = parse_date(s.get("birth"))
        if not b:
            continue
        for y in (t.year, t.year + 1):
            try:
                nb = b.replace(year=y)
            except ValueError:
                nb = date(y, 3, 1)
            if 0 <= (nb - t).days <= days:
                out.append((nb, s))
                break
    out.sort(key=lambda x: x[0])
    return out


def year_students(dept_id, year=None):
    import auth
    year = year or auth.current_year()
    return [s for s in store.all("students") if s.get("dept_id") == dept_id and s.get("year") == year]


def visible_students(user, dept_id, include_left=False, year=None):
    import auth
    if not dept_id or not auth.has(user, "students"):
        return []
    rows = year_students(dept_id, year)
    if not auth.class_scope_all(user):
        mine = auth.my_class_ids(user)
        rows = [s for s in rows if s.get("class_id") in mine]
    if not include_left:
        rows = [s for s in rows if s.get("status") not in ("졸업", "이동")]
    rows.sort(key=lambda s: s.get("name", ""))
    return rows


# ---------------- 주일 예배 보고서 ----------------
def short_class(name):
    """'중1 남자반' → '중1남', '고2 여자A반' → '고2여A'"""
    import re
    m = re.fullmatch(r"(중|고)(\d)\s*(?:(남|여)자?)?\s*([A-Za-z]?)반?", (name or "").strip())
    return "".join(g or "" for g in m.groups()) if m else (name or "")


def report_row(dept_id, date_str):
    rows = [r for r in store.find("reports", dept_id=dept_id, date=date_str)]
    return rows[0] if rows else None


def save_report(user, dept_id, date_str, changes):
    changes = {**changes, "updated_by": user["name"], "updated_at": now_str()}
    r = report_row(dept_id, date_str)
    if r:
        store.update("reports", r["id"], changes)
    else:
        store.insert("reports", {"dept_id": dept_id, "date": date_str, **changes})


def offering_kinds():
    return [k.strip() for k in (store.setting("offering_kinds") or "").split(",") if k.strip()]


def offerings_on(dept_id, date_str):
    return {o["kind"]: o for o in store.find("offerings", dept_id=dept_id, date=date_str)}


def save_offerings(user, dept_id, date_str, values):
    """values: {kind: (count, amount)} — 둘 다 비면 기존 기록 삭제"""
    old = offerings_on(dept_id, date_str)
    ts = now_str()
    ins, upd, dele = [], [], []
    for kind, (cnt, amt) in values.items():
        cnt, amt = str(to_int(cnt, 0) or ""), str(to_int(amt, 0) or "")
        o = old.get(kind)
        if not cnt and not amt:
            if o:
                dele.append(o["id"])
            continue
        ch = {"count": cnt, "amount": amt, "updated_by": user["name"], "updated_at": ts}
        if o:
            upd.append((o["id"], ch))
        else:
            ins.append({"dept_id": dept_id, "date": date_str, "kind": kind, **ch})
    store.insert_many("offerings", ins)
    store.update_many("offerings", upd)
    if dele:
        store.delete_many("offerings", dele)
    audit(user, "헌금저장", "offerings", "", f"{date_str} {len(ins) + len(upd)}건")


def class_notes_on(dept_id, date_str):
    return {n["class_id"]: n for n in store.find("class_notes", dept_id=dept_id, date=date_str)}


def save_class_note(user, dept_id, class_id, date_str, memo):
    memo = (memo or "").strip()
    old = [n for n in store.find("class_notes", date=date_str) if n["class_id"] == class_id]
    if old:
        if old[0]["memo"] != memo:
            store.update("class_notes", old[0]["id"], {"memo": memo, "by": user["name"], "updated_at": now_str()})
    elif memo:
        store.insert("class_notes", {"date": date_str, "dept_id": dept_id, "class_id": class_id, "memo": memo,
                                     "by": user["name"], "updated_at": now_str()})


def report_staff(dept_id, year=None):
    """보고서 교사 출결 대상: 그 학년도 부서 교사(전도사 제외). (표시 반명, 교사) 목록 — 반 순서대로"""
    import auth
    year = year or auth.current_year()
    classes = auth.year_classes(dept_id, year, include_inactive=False)
    order = {c["id"]: i for i, c in enumerate(classes)}
    names = {c["id"]: short_class(c["name"]) for c in classes}
    out = []
    for s in store.all("staff"):
        if s.get("student_id"):  # 임원팀·예배팀 학생 계정
            continue
        is_head = "부장" in (s.get("position") or "") + (s.get("ministry") or "")
        # 교역자(관리자 권한)는 빼되, 관리자 권한을 받은 부장은 교사 출결에 넣음
        if s.get("active") == "N" or (s.get("role") == "admin" and not is_head) or not auth.in_year(s, year):
            continue
        ds = [d for d in (s.get("dept_ids") or "").split(",") if d]
        if ds and dept_id not in ds:
            continue
        cids = [c for c in (s.get("class_ids") or "").split(",") if c in order]
        if cids:
            label, key = ",".join(names[c] for c in cids), (0, min(order[c] for c in cids))
        else:
            label = (s.get("ministry") or s.get("position") or "").split(",")[0].strip()
            label = label.replace(" 담임", "") or "교사"
            key = (2, 0) if s.get("role") == "head" or is_head else (1, 0)
        out.append((key, label, s))
    out.sort(key=lambda x: (x[0], x[1], x[2]["name"]))
    return [(label, s) for _, label, s in out]


def staff_attendance_on(dept_id, date_str):
    return {r["staff_id"]: r for r in store.find("staff_attendance", dept_id=dept_id, date=date_str)}


def save_staff_attendance(user, dept_id, date_str, marks):
    """marks: {staff_id: (status, reason)}"""
    old = staff_attendance_on(dept_id, date_str)
    ts = now_str()
    ins, upd, dele = [], [], []
    for sid, (st, rs) in marks.items():
        o = old.get(sid)
        if not st:
            if o:
                dele.append(o["id"])
            continue
        if o:
            if o["status"] != st or o["reason"] != (rs or ""):
                upd.append((o["id"], {"status": st, "reason": rs or "", "updated_at": ts}))
        else:
            ins.append({"date": date_str, "dept_id": dept_id, "staff_id": sid, "status": st,
                        "reason": rs or "", "updated_at": ts})
    store.insert_many("staff_attendance", ins)
    store.update_many("staff_attendance", upd)
    if dele:
        store.delete_many("staff_attendance", dele)


def upcoming_plans(dept_id, date_str, days=35):
    d = parse_date(date_str) or today()
    end = (d + timedelta(days=days)).isoformat()
    rows = [p for p in store.find("plans", dept_id=dept_id)
            if (p.get("end_date") or p["date"]) >= date_str and p["date"] <= end]
    return sorted(rows, key=plan_key)


def plan_key(p):
    """일정 정렬: 날짜 → 시각 (시각이 없는 종일 일정이 먼저)"""
    return p["date"], p.get("time") or ""


def plan_when(p, on=None):
    """'07-24 14:00 ~ 07-26 12:00', '12-19 14:00 ~ 16:00', '01-04'.  on(날짜)을 주면 그날 하루 기준의 시각만"""
    d, e, t1, t2 = p["date"], p.get("end_date") or p["date"], p.get("time") or "", p.get("end_time") or ""
    if on:
        if d == e:
            return f"{t1} ~ {t2}" if t2 else t1
        return t1 if on == d else f"~ {t2}" if on == e and t2 else ""
    start = f"{d[5:]} {t1}".strip()
    end = f"{e[5:] if e != d else ''} {t2}".strip()
    return f"{start} ~ {end}" if end else start


def korean_md(date_str):
    d = parse_date(date_str)
    return f"{d.month}월{d.day}일" if d else date_str


def plan_line(p):
    """보고서용 한 줄: '12월19일 14:00 성탄리허설'"""
    return " ".join(x for x in (korean_md(p["date"]), p.get("time"), p["title"]) if x)


def report_data(dept_id, date_str, year=None):
    """예배 보고서 한 장에 필요한 값 전부 (반·학생·교사는 그 학년도 기준)"""
    import auth
    year = year or auth.current_year()
    rep = report_row(dept_id, date_str) or {}
    classes = auth.year_classes(dept_id, year, include_inactive=False)
    students = [s for s in year_students(dept_id, year) if s.get("status") not in ("졸업", "이동")]
    att = {r["student_id"]: r for r in attendance_on(date_str, dept_id=dept_id)}
    class_rows = []
    for c in classes:
        mem = sorted([s for s in students if s.get("class_id") == c["id"]], key=lambda s: s["name"])
        if not mem:
            continue
        pres = [s["name"] for s in mem if att.get(s["id"], {}).get("status") in PRESENT_STATUS]
        absn = []
        for s in mem:
            r = att.get(s["id"])
            if r and r["status"] in PRESENT_STATUS:
                continue
            reason = (r or {}).get("reason", "").strip()
            absn.append(f"{s['name']}({reason})" if reason else s["name"])
        class_rows.append({"name": short_class(c["name"]), "enrolled": len(mem), "present": len(pres),
                           "present_names": pres, "absent_names": absn,
                           "checked": sum(1 for s in mem if s["id"] in att)})
    # 반 미배정 새친구 중 그날 출석(첫 방문 포함)
    nc_first = {n["student_id"]: n for n in store.find("newcomers", dept_id=dept_id) if n.get("first_visit") == date_str}
    loose = [s for s in students if not s.get("class_id") and
             (s["id"] in nc_first or att.get(s["id"], {}).get("status") in PRESENT_STATUS)]
    newcomer_auto = len(loose)
    typed = str(rep.get("newcomer_count") or "").strip()  # 보고서에서 직접 입력한 인원이 있으면 우선
    newcomer_present = max(0, to_int(typed, newcomer_auto)) if typed else newcomer_auto
    # 교사
    st_att = staff_attendance_on(dept_id, date_str)
    staff_rows = []
    for label, s in report_staff(dept_id, year):
        r = st_att.get(s["id"])
        staff_rows.append({"label": label, "name": s["name"],
                           "mark": "○" if r and r["status"] == "출석" else ("-" if r else ""),
                           "reason": (r or {}).get("reason", "")})
    # 공유사항: 반 메모 + 새친구 + 추가 메모
    cname = {c["id"]: short_class(c["name"]) for c in classes}
    notes = []
    for cid, n in sorted(class_notes_on(dept_id, date_str).items(),
                         key=lambda x: [c["id"] for c in classes].index(x[0]) if x[0] in cname else 999):
        for line in n["memo"].splitlines():
            if line.strip():
                notes.append(f"{cname.get(cid, '')}: {line.strip()}")
    by_id = {s["id"]: s for s in students}
    for sid in nc_first:
        s = by_id.get(sid)
        if s:
            info = " ".join(x for x in [s.get("school", ""), s.get("grade", "")] if x)
            notes.append(f"새친구: {s['name']}" + (f" – {info}" if info else ""))
    notes += [l.strip() for l in (rep.get("notes") or "").splitlines() if l.strip()]
    # 행사 및 계획
    events = [plan_line(p) for p in upcoming_plans(dept_id, date_str)]
    events += [l.strip().lstrip("-").strip() for l in (rep.get("events") or "").splitlines() if l.strip()]
    # 헌금
    offs = offerings_on(dept_id, date_str)
    kinds = offering_kinds() + [k for k in offs if k not in offering_kinds()]
    offering_rows = [{"kind": k, "count": to_int(offs[k]["count"]), "amount": to_int(offs[k]["amount"])}
                     for k in kinds if k in offs]
    staff_all = store.all("staff")
    head = next((s["name"] for s in staff_all if s.get("active") != "N" and auth.in_year(s, year)
                 and (s.get("role") == "head" or "부장" in (s.get("ministry") or "") + (s.get("position") or ""))
                 and (not s.get("dept_ids") or dept_id in s["dept_ids"].split(","))), "")
    pastor = next((s["name"] for s in staff_all if s.get("role") == "admin" and s.get("active") != "N"
                   and auth.in_year(s, year) and "전도사" in (s.get("position") or "")), "") or \
        next((s["name"] for s in staff_all if s.get("role") == "admin" and s.get("active") != "N"), "")
    return {
        "date": date_str, "report": rep, "classes": class_rows, "staff": staff_rows,
        "newcomer_present": newcomer_present, "newcomer_auto": newcomer_auto,
        "enrolled_total": sum(c["enrolled"] for c in class_rows),
        "present_total": sum(c["present"] for c in class_rows) + newcomer_present,
        "staff_total": len(staff_rows), "staff_present": sum(1 for s in staff_rows if s["mark"] == "○"),
        "notes": notes, "events": events, "offerings": offering_rows,
        "offering_total": sum(o["amount"] for o in offering_rows),
        "head": head, "pastor": pastor,
    }


# ---------------------------------------------------------------- 예산 결산
EVENT_WORDS = ("행사", "수련회", "캠프")


def budget_data(dept_id, year):
    """그 해 예산 항목과 집행 내역(날짜순).

    집행의 연도는 사용일 기준이라 다른 해의 항목에 연결된 집행이 있을 수 있습니다.
    합계에서 빠지지 않도록 그런 항목은 예산액 0, other_year=True 로 함께 돌려줍니다.
    """
    items = [b for b in store.find("budget_items", dept_id=dept_id) if b.get("year") == year]
    exps = sorted([e for e in store.find("expenses", dept_id=dept_id) if e.get("year") == year],
                  key=lambda e: (e.get("date", ""), e.get("created_at", "")))
    have = {b["id"] for b in items}
    for iid in dict.fromkeys(e.get("item_id") for e in exps):
        if iid not in have:
            b = store.get("budget_items", iid) or {"id": iid, "name": "항목 없음", "category": "기타", "year": ""}
            label = f"{b['name']} ({b['year']}년 항목)" if b.get("year") else b["name"]
            items.append({**b, "name": label, "amount": "0", "other_year": True})
    items.sort(key=lambda b: (b.get("category", ""), b["name"]))
    return items, exps


def item_event_date(item):
    """행사 일시: 항목에 적은 값, 없으면 같은 이름의 연간 일정 날짜"""
    if (item.get("event_date") or "").strip():
        return item["event_date"].strip()
    p = next((p for p in store.find("plans", dept_id=item.get("dept_id"), year=item.get("year"))
              if p.get("title", "").strip() == item["name"].strip() and parse_date(p.get("date"))), None)
    if not p:
        return ""
    end = p.get("end_date")
    return korean_md(p["date"]) + (f" ~ {korean_md(end)}" if parse_date(end) and end != p["date"] else "")


def average_attendance(dept_id, year):
    """(교사, 학생) 예배일 평균 출석 인원. 기록이 없으면 None"""
    ids = {s["id"] for s in year_students(dept_id, year)}

    def avg(rows):
        days = {}
        for r in rows:
            days[r["date"]] = days.get(r["date"], 0) + (r["status"] in PRESENT_STATUS)
        return int(sum(days.values()) / len(days) + .5) if days else None

    return (avg(r for r in store.find("staff_attendance", dept_id=dept_id) if r["date"][:4] == year),
            avg(r for r in store.all("attendance") if r["student_id"] in ids))


def settlement_data(dept_id, year):
    """결산 세부내역서 한 부에 필요한 값 (승인된 집행만 합산)"""
    import auth
    from data.schema import EXPENSE_KINDS
    items, exps = budget_data(dept_id, year)
    exps = [e for e in exps if e["status"] == "승인"]
    groups, unsorted_n = {}, 0
    for b in items:
        rows = [e for e in exps if e.get("item_id") == b["id"]]
        cat = (b.get("category") or "").strip().lstrip("0123456789").lstrip(". )") or "기타"
        event = any(w in cat + b["name"] for w in EVENT_WORDS) or any(e.get("kind") in ("임대비", "행사비") for e in rows)
        lines = []
        if event:
            sums = dict.fromkeys(EXPENSE_KINDS, 0)
            for e in rows:
                if e.get("kind") not in sums:
                    unsorted_n += 1
                sums[e["kind"] if e.get("kind") in sums else "기타"] += to_int(e["amount"])
            lines = [(k + (f"({EXPENSE_KINDS[k]})" if EXPENSE_KINDS[k] else ""), v) for k, v in sums.items()]
            people = max([to_int(e.get("participants")) for e in rows], default=0)
            lines.append((f"참여인원 : {people or chr(0xa0) * 4}명", None))
        else:
            sums = {}
            for e in rows:
                sums[e["title"]] = sums.get(e["title"], 0) + to_int(e["amount"])
            lines = list(sums.items())
        groups.setdefault(cat, []).append({
            "name": b["name"], "event": event, "date": item_event_date(b) if event else "", "lines": lines,
            "total": sum(to_int(e["amount"]) for e in rows), "first": rows[0]["date"] if rows else "9999"})
    for g in groups.values():
        g.sort(key=lambda x: (x["first"], x["name"]))
    ordered = sorted(groups.items(), key=lambda g: (not any(x["event"] for x in g[1]), g[0] == "기타", g[0]))
    staff = [s for s in store.all("staff") if s.get("active") != "N" and not s.get("student_id") and auth.in_year(s, year)
             and (dept_id in s["dept_ids"].split(",") if s.get("dept_ids") else s.get("role") == "accountant")]
    acc = next((s for s in staff if s.get("role") == "accountant"), None) or \
        next((s for s in staff if "회계" in (s.get("ministry") or "") + (s.get("position") or "")), {})
    teachers, students = average_attendance(dept_id, year)
    return {"year": year, "groups": ordered, "budget": sum(to_int(b["amount"]) for b in items),
            "spent": sum(to_int(e["amount"]) for e in exps), "unsorted": unsorted_n,
            "teachers": teachers, "students": students,
            "accountant": acc.get("name", ""), "phone": acc.get("phone", "")}
