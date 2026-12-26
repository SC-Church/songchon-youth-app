"""여러 학년도에 나뉜 같은 학생의 사진·개인정보를 하나로 맞춥니다 (학년·반·상태는 학년도별 그대로).

    python tools/sync_students.py            # 미리보기 (저장하지 않음, 인원수만 출력)
    python tools/sync_students.py --apply    # 학생 표를 local_data/ 에 백업한 뒤 저장
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import services as sv  # noqa: E402
from data import store  # noqa: E402
from data.base import now_str  # noqa: E402


def main(apply):
    print("저장소:", config.DATA_BACKEND)
    rows = {s["id"]: s for s in store.all("students")}
    links, changes = sv.plan_student_links(sync_all=True)
    print(f"새로 이을 학생 {len(links)}명, 고칠 학생 줄 {len(changes)}개")
    fill, over = Counter(), Counter()
    for sid, ch in changes.items():
        for k in ch:
            (over if rows[sid].get(k) else fill)[(rows[sid]["year"], k)] += 1
    for title, c in (("빈칸 채움", fill), ("다른 값으로 바뀜", over)):
        print(f"[{title}]")
        for (year, k), n in sorted(c.items()):
            print(f"  {year} {k}: {n}")
    if not apply:
        print("미리보기입니다. 저장하려면 --apply")
        return
    os.makedirs(config.LOCAL_DATA_DIR, exist_ok=True)
    path = os.path.join(config.LOCAL_DATA_DIR, f"students_backup_{now_str().replace(':', '').replace(' ', '_')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(list(rows.values()), f, ensure_ascii=False, indent=1)
    print("백업:", path)
    sv.link_students(sync_all=True)
    print("저장했습니다.")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--apply"]):
        sys.exit(__doc__)
    main("--apply" in sys.argv)
