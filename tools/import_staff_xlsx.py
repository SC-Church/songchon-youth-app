"""교사 명단 엑셀(xlsx)로 교사 정보를 새로 입력합니다. 기존 교사 계정은 (모든 학년도) 모두 삭제합니다.

담당 반은 지정한 학년도의 반에서 찾고, 교사는 그 학년도 명단에 들어갑니다.

엑셀 형식: '반구분 | 이름 | 연락처' (반구분 예: 중1남, 고2여, 회계, 부장, 전도사님, 예배팀, 미정)
로그인 아이디 = 연락처 숫자, 초기 비밀번호 = 1225 (로그인 후 '내 정보'에서 변경)

    python tools/import_staff_xlsx.py 2027 "부서/청소년부/2027/2027년 청소년부 교사.xlsx"
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl  # noqa: E402

import auth  # noqa: E402
from data import store  # noqa: E402

DEPT_NAME = "청소년부"
INITIAL_PASSWORD = "1225"
# 반구분 → (역할, 직분)
SPECIAL = {
    "전도사님": ("admin", "전도사"),
    "전도사": ("admin", "전도사"),
    "부장": ("head", "부장집사"),
    "회계": ("accountant", "회계"),
}


def s(v):
    return "" if v is None else str(v).strip()


def main(year, path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for r in ws.iter_rows(values_only=True):
        cells = [s(v) for v in r]
        if "반구분" in cells:
            col = cells.index("반구분")
            continue
        if "col" in locals() and len(cells) > col + 2 and cells[col + 1]:
            rows.append((cells[col], cells[col + 1], cells[col + 2]))

    dept = next(d for d in store.all("departments") if d["name"] == DEPT_NAME)
    classes = {c["name"]: c["id"] for c in store.all("classes")
               if c["dept_id"] == dept["id"] and c.get("year") == year}

    merged = {}  # 같은 사람이 여러 줄에 나오면 합침
    for label, name, phone in rows:
        key = (name, phone)
        st = merged.setdefault(key, {"labels": [], "name": name, "phone": phone})
        st["labels"].append(label)

    new_rows = []
    for st in merged.values():
        role, position, class_ids, ministry = "teacher", "교사", [], []
        for label in st["labels"]:
            m = re.fullmatch(r"(중|고)(\d)(남|여)", label)
            if label in SPECIAL:
                role, position = SPECIAL[label]
                ministry.append(label.replace("님", ""))
            elif m:
                cname = f"{m.group(1)}{m.group(2)} {'남자' if m.group(3) == '남' else '여자'}반"
                if cname in classes:
                    class_ids.append(classes[cname])
                ministry.append(f"{cname} 담임")
            else:
                ministry.append(label)
        digits = re.sub(r"\D", "", st["phone"])
        new_rows.append({
            "dept_ids": "" if role == "admin" else dept["id"],
            "name": st["name"], "phone": st["phone"], "position": position,
            "ministry": ", ".join(ministry), "role": role,
            "class_ids": ",".join(class_ids),
            "username": digits, "password_hash": auth.hash_pw(INITIAL_PASSWORD) if digits else "",
            "active": "Y", "years": year,
        })

    if not any(r["role"] == "admin" for r in new_rows):
        sys.exit("명단에 전도사(관리자)가 없어 중단합니다. 기존 교사를 지우면 로그인할 수 없게 됩니다.")

    old = store.all("staff")
    store.delete_many("staff", [x["id"] for x in old])
    print(f"staff: {len(old)}명 삭제")
    store.insert_many("staff", new_rows)
    print(f"staff: {len(new_rows)}명 입력")
    for r in new_rows:
        print(f"  {r['name']}\t{r['role']}\t{r['ministry']}\t아이디 {r['username']}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or not sys.argv[1].isdigit():
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
