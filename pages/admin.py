import io

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from dash import Input, Output, State, callback, dcc, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str
from data.schema import TABLES

dash.register_page(__name__, path="/admin", title="설정", name="설정")

SETTINGS = [
    ("absence_alert_weeks", "결석 알림 기준 (사유 없는 연속 결석 N회 이상)"),
    ("absence_escalate_weeks", "교역자 보고 기준 (연속 결석 N회 이상)"),
    ("newcomer_settle_weeks", "새친구 정착 확인 기간 (주)"),
    ("newcomer_settle_count", "정착 인정 출석 횟수"),
    ("retention_years", "졸업·이동 후 개인정보 보관 기간 (년)"),
]
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
IMPORT_COLS = ["이름", "반", "성별", "생년월일", "전화번호", "학교", "학년", "아버지", "아버지 연락처", "어머니",
               "어머니 연락처", "주소", "세례", "참고사항"]
COL_MAP = {"이름": "name", "성별": "gender", "생년월일": "birth", "전화번호": "phone", "학교": "school", "학년": "grade",
           "아버지": "father_name", "아버지 연락처": "father_phone", "어머니": "mother_name", "어머니 연락처": "mother_phone",
           "주소": "address", "세례": "baptism", "참고사항": "note"}


def _card(title, *children):
    return dbc.Card(dbc.CardBody([html.Div(title, className="fw-bold mb-2"), *children]), className="mb-3 shadow-sm")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "admin"):
        return ui.denied()
    import config
    backend = {"supabase": "Supabase", "gsheets": "구글 시트"}.get(config.DATA_BACKEND, "로컬(체험용)")
    items = [
        html.Div(id="ad-msg"),
        _card("알림·관리 기준",
              dbc.Row([ui.field(label, dbc.Input(id=f"set-{k}", type="number", value=store.setting(k)), md=6)
                       for k, label in SETTINGS] +
                      [ui.field("출석 기준 요일", dbc.Select(id="set-attendance_weekday",
                                                         options=[{"label": w + "요일", "value": str(i)} for i, w in enumerate(WEEKDAYS)],
                                                         value=store.setting("attendance_weekday")), md=6),
                       ui.field("기본 학년도 (로그인하면 처음 보이는 학년도)", dbc.Select(
                           id="set-default_year", options=[{"label": "자동 (가장 최근 학년도)", "value": ""}] +
                           [{"label": f"{y}학년도", "value": y} for y in auth.year_options()],
                           value=store.setting("default_year") or ""), md=6)]),
              dbc.Button("설정 저장", id="set-save", color="primary", size="sm")),
        _card(f"엑셀로 학생 일괄 등록 (현재 부서 · {auth.current_year()}학년도)",
              html.Div(["양식을 내려받아 작성한 뒤 올리세요. '반' 칸은 반 이름과 똑같이 적으면 자동 배정되고, "
                        "없는 반 이름이면 새로 만듭니다. 이름과 전화번호가 같은 학생은 건너뜁니다."], className="small text-muted mb-2"),
              dbc.Button("양식 내려받기", id="im-template", size="sm", color="outline-secondary", className="mb-2"),
              ui.upload("im-file", "엑셀 파일 선택 (.xlsx)", accept=".xlsx,.xls,.csv"),
              html.Div(id="im-msg", className="mt-2")),
        _card("백업·데이터",
              html.Div(f"저장 방식: {backend}", className="small mb-2"),
              dbc.Button("전체 데이터 엑셀 백업 (저장소 백업 폴더에도 보관)", id="bk-export", size="sm", color="outline-success", className="me-2 mb-2"),
              dbc.Button("데이터 다시 읽기", id="bk-refresh", size="sm", color="outline-secondary", className="mb-2"),
              html.Div("시트를 직접 고친 뒤에는 '다시 읽기'를 누르면 바로 반영됩니다.", className="small text-muted")),
        _card("개인정보 파기",
              html.Div(f"졸업·이동 처리 후 보관기간({store.setting('retention_years')}년)이 지난 학생의 연락처·주소·사진 등을 지웁니다 "
                       "(이름·출석 통계는 남음).", className="small text-muted mb-2"),
              dcc.ConfirmDialogProvider(dbc.Button("보관기간 지난 정보 파기", color="outline-danger", size="sm"),
                                        id="pg-go", message="보관기간이 지난 학생 개인정보를 파기합니다. 되돌릴 수 없습니다. 진행할까요?")),
        dcc.Download(id="ad-dl"),
    ]
    if auth.has(u, "audit"):
        items.append(_card("접근·변경 기록",
                           dbc.Input(id="au-q", placeholder="이름·작업 검색", debounce=True, className="mb-2"),
                           html.Div(id="au-list")))
    return ui.page("설정", *items)


@callback(Output("ad-msg", "children"), Input("set-save", "n_clicks"),
          *[State(f"set-{k}", "value") for k, _ in SETTINGS], State("set-attendance_weekday", "value"),
          State("set-default_year", "value"), prevent_initial_call=True)
def save_settings(n, *vals):
    u = auth.current_user()
    if not n or not auth.has(u, "admin"):
        raise PreventUpdate
    *vals, default_year = vals
    keys = [k for k, _ in SETTINGS] + ["attendance_weekday"]
    if auth.has(u, "admin") and (default_year or "") != (store.setting("default_year") or ""):
        store.set_setting("default_year", default_year if auth.valid_year(default_year) else "")
    for k, v in zip(keys, vals):
        if v not in (None, ""):
            store.set_setting(k, str(sv.to_int(v)))
    sv.audit(u, "설정변경", "settings", "", dict(zip(keys, vals)))
    return ui.note("설정을 저장했습니다.")


@callback(Output("ad-dl", "data"), Input("im-template", "n_clicks"), prevent_initial_call=True)
def template(n):
    buf = io.BytesIO()
    pd.DataFrame([{"이름": "홍길동", "반": "중1 남자반", "성별": "남", "생년월일": "2013-05-01", "전화번호": "010-0000-0000"}],
                 columns=IMPORT_COLS).to_excel(buf, index=False)
    return dcc.send_bytes(buf.getvalue(), "학생등록_양식.xlsx")


@callback(Output("im-msg", "children"), Input("im-file", "contents"), State("im-file", "filename"), prevent_initial_call=True)
def import_students(contents, filename):
    u = auth.current_user()
    if not contents or not auth.has(u, "admin"):
        raise PreventUpdate
    data, _ = sv.decode_upload(contents)
    try:
        if (filename or "").lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(data), dtype=str)
        else:
            df = pd.read_excel(io.BytesIO(data), dtype=str)
    except Exception as e:
        return ui.note(f"파일을 읽을 수 없습니다: {e}", "danger", 10000)
    df = df.fillna("")
    df.columns = [str(c).strip() for c in df.columns]
    if "이름" not in df.columns:
        return ui.note("'이름' 열이 필요합니다. 양식을 확인하세요.", "danger")
    dept = auth.current_dept_id(u)
    year = auth.current_year()
    classes = {c["name"]: c["id"] for c in auth.year_classes(dept, year)}
    existing = {(s["name"], s.get("phone", "")) for s in sv.year_students(dept, year)}
    rows, skipped, new_classes = [], 0, []
    for _, r in df.iterrows():
        name = str(r.get("이름", "")).strip()
        if not name:
            continue
        rec = {v: str(r.get(k, "")).strip() for k, v in COL_MAP.items()}
        if rec["birth"]:
            rec["birth"] = rec["birth"][:10]
        if (name, rec["phone"]) in existing:
            skipped += 1
            continue
        cname = str(r.get("반", "")).strip()
        cid = ""
        if cname:
            if cname not in classes:
                c = store.insert("classes", {"dept_id": dept, "year": year, "name": cname, "active": "Y", "sort": str(len(classes) + 1)})
                classes[cname] = c["id"]
                new_classes.append(cname)
            cid = classes[cname]
        rows.append({**rec, "dept_id": dept, "year": year, "class_id": cid, "status": "재적", "consent_privacy": "N",
                     "registered_at": sv.today().isoformat(), "updated_at": now_str()})
        existing.add((name, rec["phone"]))
    store.insert_many("students", rows)
    sv.link_students(dept)
    sv.audit(u, "학생 엑셀등록", "students", "", f"{len(rows)}명")
    msg = f"{len(rows)}명을 등록했습니다. 중복으로 건너뜀 {skipped}명."
    if new_classes:
        msg += f" 새로 만든 반: {', '.join(new_classes)}"
    return ui.note(msg, duration=15000)


@callback(Output("ad-dl", "data", allow_duplicate=True), Input("bk-export", "n_clicks"), prevent_initial_call=True)
def backup(n):
    u = auth.current_user()
    if not n or not auth.has(u, "admin"):
        raise PreventUpdate
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        for t, cols in TABLES.items():
            rows = store.all(t)
            if t == "staff":
                rows = [{**r, "password_hash": ""} for r in rows]
            pd.DataFrame(rows, columns=cols).to_excel(xw, sheet_name=t[:31], index=False)
    name = f"청소년부_백업_{now_str().replace(':', '').replace(' ', '_')}.xlsx"
    try:  # 저장소 백업 폴더(드라이브 07_백업 / Supabase backup/)에도 보관
        store.save_file(buf.getvalue(), name,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "backup")
    except Exception:
        pass
    sv.audit(u, "전체백업")
    return dcc.send_bytes(buf.getvalue(), name)


@callback(Output("ad-msg", "children", allow_duplicate=True), Input("bk-refresh", "n_clicks"), prevent_initial_call=True)
def refresh(n):
    u = auth.current_user()
    if not n or not auth.has(u, "admin"):
        raise PreventUpdate
    store.refresh()
    return ui.note("데이터를 다시 읽었습니다.")


@callback(Output("ad-msg", "children", allow_duplicate=True), Input("pg-go", "submit_n_clicks"), prevent_initial_call=True)
def purge(n):
    u = auth.current_user()
    if not n or not auth.has(u, "admin"):
        raise PreventUpdate
    cnt = sv.purge_expired(u)
    return ui.note(f"{cnt}명의 개인정보를 파기했습니다." if cnt else "파기할 대상이 없습니다.")


@callback(Output("au-list", "children"), Input("au-q", "value"))
def audit_list(q):
    u = auth.current_user()
    if not auth.has(u, "audit"):
        raise PreventUpdate
    rows = sorted(store.all("audit_log"), key=lambda r: r["ts"], reverse=True)
    if q:
        rows = [r for r in rows if q in r["user"] or q in r["action"] or q in r.get("detail", "")]
    rows = rows[:200]
    return ui.table(["시각", "사용자", "작업", "내용"], [[r["ts"][5:16], r["user"], r["action"], r.get("detail", "")] for r in rows])
