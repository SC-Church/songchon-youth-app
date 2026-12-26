"""교적부 엑셀(xlsx)로 청소년부 한 학년도의 학생 정보를 새로 입력합니다.

그 학년도의 기존 학생과 학생에 딸린 기록(출석, 심방, 새친구, 반 이동 이력, 그룹 멤버, 사진)은 삭제합니다.
다른 학년도 학생은 지우지 않으며, 같은 학생이면 이어서 사진·개인정보를 맞춥니다.

    python tools/import_students_xlsx.py 2027 "부서/청소년부/2027/2027년 송촌장로교회 청소년부 교적부.xlsx"
"""
import datetime as dt
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl  # noqa: E402

from data import store  # noqa: E402
from data.base import new_id  # noqa: E402
import services as sv  # noqa: E402

DEPT_NAME = "청소년부"
GRADES = ["중1", "중2", "중3", "고1", "고2", "고3"]
PHONE = re.compile(r"01\d-?\d{3,4}-?\d{4}")


def s(v):
    return "" if v is None else str(v).strip()


def parse_birth(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%Y-%m-%d"), ""
    t = s(v)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        return t, ""
    return "", (f"생년월일 원본: {t}" if t else "")


def parse_parents(text):
    """'부: 이름 (010-...)\n모: 이름 (010-...)' → (부 이름, 부 전화, 모 이름, 모 전화, 기타)"""
    out = {"부": ["", ""], "모": ["", ""]}
    extra = []
    for line in s(text).split("\n"):
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(부|모)\s*:\s*(.*)$", line)
        if not m:
            extra.append(line)
            continue
        key, rest = m.group(1), m.group(2)
        phone = PHONE.search(rest)
        ph = phone.group(0) if phone else ""
        name = PHONE.sub("", rest)
        name = re.sub(r"[()]", " ", name).strip()
        if name.upper() == "X":
            name = ""
        out[key] = [name, ph]
    return out["부"][0], out["부"][1], out["모"][0], out["모"][1], " ".join(extra)


def label_of(r):
    """반 이름에서 A/B 구분은 없앰: '중3남A' → '중3남'"""
    return re.sub(r"[A-Z]$", "", s(r[2]))


def class_key(label):
    """'중3남A' → ('중3', '남', 'A')"""
    m = re.fullmatch(r"(중|고)(\d)(남|여)([A-Z]?)", label)
    return m.group(1) + m.group(2), m.group(3), m.group(4)


def class_name(grade, gender, suffix):
    return f"{grade} {'남자' if gender == '남' else '여자'}{suffix}반"


def main(year, path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if s(r[4])]

    dept = next((d for d in store.all("departments") if d["name"] == DEPT_NAME), None)
    if not dept:
        sys.exit(f"부서 '{DEPT_NAME}'를 찾을 수 없습니다.")
    dept_id = dept["id"]

    # ---- 반 정리: 기존 반은 이름을 맞춰 재사용(교사 배정 유지), 없는 반은 추가 ----
    labels = sorted({label_of(r) for r in rows},
                    key=lambda l: (GRADES.index(class_key(l)[0]), class_key(l)[1] != "남", class_key(l)[2]))
    classes = [c for c in store.all("classes") if c["dept_id"] == dept_id and c.get("year") == year]
    by_gg = {}
    for c in classes:
        by_gg.setdefault((c["grade"], c["gender"]), []).append(c)
    label_to_cid, renames, new_classes, used = {}, [], [], set()
    for label in labels:
        grade, gender, suffix = class_key(label)
        name = class_name(grade, gender, suffix)
        same = next((c for c in classes if c["name"] == name and c["id"] not in used), None)
        cand = same or next((c for c in by_gg.get((grade, gender), []) if c["id"] not in used), None)
        if cand:
            used.add(cand["id"])
            label_to_cid[label] = cand["id"]
            if cand["name"] != name or cand["active"] != "Y":
                renames.append((cand["id"], {"name": name, "active": "Y", "merged_into": ""}))
        else:
            cid = new_id()
            label_to_cid[label] = cid
            new_classes.append({"id": cid, "dept_id": dept_id, "name": name, "grade": grade,
                                "gender": gender, "active": "Y", "year": year})
    # 정렬 순서: 학년 → 남/여 → A/B (사용하지 않는 반도 학년 위치 유지)
    def sort_key(c):
        name = c["name"]
        return (GRADES.index(c["grade"]) if c["grade"] in GRADES else 99,
                c["gender"] != "남", name)
    all_classes = {c["id"]: dict(c) for c in classes}
    for cid, ch in renames:
        all_classes[cid].update(ch)
    for c in new_classes:
        all_classes[c["id"]] = c
    all_ids = [c["id"] for c in sorted(all_classes.values(), key=sort_key)]

    # ---- 기존 학생 및 딸린 기록 삭제 ----
    students = [st for st in store.all("students") if st.get("dept_id") == dept_id and st.get("year") == year]
    sids = {st["id"] for st in students}
    shared = {st.get("photo_file_id") for st in store.all("students") if st["id"] not in sids}
    for st in students:
        if st.get("photo_file_id") and st["photo_file_id"] not in shared:
            try:
                store.delete_file(st["photo_file_id"])
            except Exception as e:  # 사진 삭제 실패는 무시
                print("사진 삭제 실패:", st["photo_file_id"], e)
    for table in ("attendance", "visits", "newcomers", "class_history", "group_members", "team_attendance"):
        ids = [r["id"] for r in store.all(table) if r.get("student_id") in sids]
        if ids:
            store.delete_many(table, ids)
        print(f"{table}: {len(ids)}건 삭제")
    store.delete_many("students", list(sids))
    print(f"students: {len(sids)}명 삭제")

    # ---- 반 반영 ----
    if new_classes:
        store.insert_many("classes", new_classes)
    updates = dict(renames)
    for i, cid in enumerate(all_ids, 1):
        updates.setdefault(cid, {})["sort"] = str(i)
    store.update_many("classes", list(updates.items()))

    # ---- 학생 입력 ----
    today = dt.date.today().strftime("%Y-%m-%d")
    new_rows = []
    for r in rows:
        label = label_of(r)
        grade, gender, _ = class_key(label)
        birth, birth_note = parse_birth(r[5])
        fn, fp, mn, mp, extra = parse_parents(r[9])
        notes = [s(r[11]), birth_note]
        if extra:
            notes.append(f"보호자: {extra}")
        church = " ".join(s(r[10]).split())
        if re.sub(r"(부|모)\s*:", "", church).strip():
            notes.append(f"부모님 송촌교회: {church}")
        new_rows.append({
            "dept_id": dept_id, "year": year, "class_id": label_to_cid[label], "name": s(r[4]),
            "gender": gender, "birth": birth, "phone": s(r[7]), "school": s(r[3]),
            "grade": grade, "father_name": fn, "father_phone": fp,
            "mother_name": mn, "mother_phone": mp,
            "address": " ".join(s(r[8]).split()), "baptism": s(r[6]),
            "status": "재적", "note": " / ".join(n for n in notes if n),
            "registered_at": today,
        })
    store.insert_many("students", new_rows)
    print(f"students: {len(new_rows)}명 입력, 다른 학년도와 이어진 학생 {sv.link_students(dept_id)}명")
    for label in labels:
        print(f"  {class_name(*class_key(label))}: {sum(1 for r in rows if label_of(r) == label)}명")


if __name__ == "__main__":
    if len(sys.argv) != 3 or not sys.argv[1].isdigit():
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
