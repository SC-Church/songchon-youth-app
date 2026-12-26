import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str
from data.schema import STUDENT_STATUS, VISIT_METHODS, PRESENT_STATUS

dash.register_page(__name__, path_template="/students/<sid>", title="학생 정보", name="학생 정보")

TEXT_FIELDS = [("name", "이름 *"), ("phone", "학생 전화번호"), ("school", "학교"), ("grade", "학년"),
               ("father_name", "아버지 이름"), ("father_phone", "아버지 연락처"),
               ("mother_name", "어머니 이름"), ("mother_phone", "어머니 연락처")]


def _class_options(u, dept, s):
    # 학생이 속한 학년도의 반만 (다른 학년도 학생을 열어도 그 학년도 반으로)
    classes = auth.visible_classes(u, (s or {}).get("dept_id") or dept, year=(s or {}).get("year") or None)
    opts = ui.opts(classes, empty="(반 미배정)")
    if s and s.get("class_id") and s["class_id"] not in {c["id"] for c in classes}:
        c = store.get("classes", s["class_id"])
        if c:
            opts.append({"label": c["name"] + " (비활성)", "value": c["id"]})
    return opts


def layout(sid=None, **_):
    u = auth.current_user()
    if not auth.has(u, "students"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    new = sid == "new"
    if new:
        if not auth.has(u, "students_edit"):
            return ui.denied()
        s = {"status": "재적", "dept_id": dept, "registered_at": sv.today().isoformat()}
        mine = [c["id"] for c in auth.visible_classes(u, dept)]
        if not auth.is_full(u) and mine:
            s["class_id"] = mine[0]
    else:
        s = store.get("students", sid)
        if not s:
            return ui.page("학생 정보", dbc.Alert("학생을 찾을 수 없습니다.", color="warning"))
        if not auth.can_view_student(u, s):
            return ui.denied()
        sv.audit(u, "학생정보 열람", "students", sid, s["name"])
    editable = new or auth.can_edit_student(u, s)
    ro = not editable

    def inp(key, label, type_="text", md=6):
        return ui.field(label, dbc.Input(id=f"sd-{key}", value=s.get(key, ""), type=type_, disabled=ro), md=md)

    form = [
        dbc.Row([
            dbc.Col([html.Img(src=ui.photo_src(s.get("photo_file_id")), id="sd-photo-img", className="avatar",
                              style={"width": "110px", "height": "110px"}),
                     html.Div(ui.upload("sd-photo", "사진 변경", accept="image/*"), className="mt-2")
                     if editable else None], xs=12, md=3, className="text-center mb-3"),
            dbc.Col(dbc.Row([
                inp("name", "이름 *"),
                ui.field("성별", dbc.Select(id="sd-gender", options=ui.list_opts(["남", "여"]), value=s.get("gender", ""),
                                          disabled=ro), md=3, width=6),
                inp("birth", "생년월일", "date", md=3),
                ui.field("반", dbc.Select(id="sd-class", options=_class_options(u, dept, s), value=s.get("class_id", ""),
                                         disabled=ro or not auth.is_full(u) and not new),
                         help=None if auth.is_full(u) else "반 이동은 전도사·부장만 가능합니다", md=6),
                ui.field("상태", dbc.Select(id="sd-status", options=ui.list_opts(STUDENT_STATUS), value=s.get("status", "재적"),
                                          disabled=ro), md=3, width=6),
                ui.field("세례", dbc.Select(id="sd-baptism", options=ui.list_opts(["", "유아세례", "입교", "세례", "학습"]),
                                          value=s.get("baptism", ""), disabled=ro), md=3, width=6),
            ]), xs=12, md=9),
        ]),
        dbc.Row([inp(k, lbl) for k, lbl in TEXT_FIELDS[1:]]),
        dbc.Row([inp("address", "주소", md=12),
                 ui.field("참고사항", dbc.Textarea(id="sd-note", value=s.get("note", ""), disabled=ro, rows=3), md=12),
                 inp("registered_at", "등록일", "date", md=4)]),
        dbc.Card(dbc.CardBody([
            html.Div("보호자 동의 (개인정보보호법: 만 14세 미만은 법정대리인 동의 필요)", className="fw-bold small mb-2"),
            dbc.Checklist(id="sd-consent", options=[{"label": "개인정보 수집·이용 동의", "value": "privacy", "disabled": ro},
                                                    {"label": "사진 촬영·게시 동의", "value": "photo", "disabled": ro}],
                          value=[v for v, k in (("privacy", "consent_privacy"), ("photo", "consent_photo")) if s.get(k) == "Y"],
                          inline=True),
            dbc.Row([inp("consent_date", "동의일", "date", md=6), inp("consent_guardian", "동의한 보호자", md=6)],
                    className="mt-2"),
        ]), className="bg-light mb-3"),
    ]
    btns = []
    if editable:
        btns.append(dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="sd-save", color="primary", className="me-2"))
    if not new and auth.is_full(u):
        btns.append(dcc.ConfirmDialogProvider(
            dbc.Button("삭제", color="outline-danger"), id="sd-del",
            message="이 학생과 출석·심방 기록을 모두 삭제할까요? (졸업·이동이면 상태 변경을 권장합니다)"))
    info_tab = html.Div(form + [html.Div(btns, className="d-flex"), html.Div(id="sd-msg", className="mt-2")])
    tabs = [dbc.Tab(info_tab, label="기본정보", tab_id="info")]
    if not new:
        tabs += [dbc.Tab(_attendance_tab(s), label="출석", tab_id="att"),
                 dbc.Tab(_visit_tab(u, s), label="심방", tab_id="visit"),
                 dbc.Tab(_history_tab(s), label="반 이력", tab_id="hist")]
    title = f"새 학생 등록 ({auth.current_year()}학년도)" if new else s["name"]
    years = None
    if not new:
        cn = sv.class_name_map()
        other = [(y, r) for y, r in sv.linked_students(s) if auth.can_view_student(u, r)]
        years = html.Div([ui.badge(f"{s.get('year', '')}학년도 · {cn.get(s.get('class_id'), '반 미배정')}", "primary")] +
                         [html.A(ui.badge(f"{y}학년도 · {cn.get(r.get('class_id'), '반 미배정')}", "light", "text-dark border"),
                                 href=f"/students/{r['id']}") for y, r in other], className="mb-2")
        if other:
            years = html.Div([years, html.Div("사진과 개인정보는 모든 학년도에 똑같이 적용됩니다. (반·학년·상태는 학년도별)",
                                              className="small-muted mb-2")])
    return ui.page(title, years, dcc.Store(id="sd-id", data=sid), dcc.Store(id="sd-photo-id", data=s.get("photo_file_id", "")),
                   dcc.Location(id="sd-loc", refresh=True),
                   dbc.Tabs(tabs, active_tab="info", className="mb-3"),
                   actions=[dbc.Button("목록", href="/students", color="light", size="sm")])


def _attendance_tab(s):
    recs = sorted(store.find("attendance", student_id=s["id"]), key=lambda r: r["date"], reverse=True)
    cn = sv.class_name_map()
    total = len(recs)
    pres = sum(1 for r in recs if r["status"] in PRESENT_STATUS)
    info = sv.absence_info({s["id"]}).get(s["id"], {})
    head = html.Div([ui.badge(f"기록 {total}회", "secondary"), ui.badge(f"출석 {pres}회", "success"),
                     ui.badge(f"출석률 {round(100 * pres / max(1, total))}%", "primary"),
                     ui.badge(f"연속결석 {info.get('streak', 0)}회", "danger") if info.get("streak") else None],
                    className="mb-2")
    rows = [[r["date"], ui.badge(r["status"], ui.STATUS_COLOR.get(r["status"], "secondary")), r.get("reason", ""),
             cn.get(r["class_id"], "")] for r in recs[:60]]
    return html.Div([head, ui.table(["날짜", "출석", "사유", "당시 반"], rows)])


def _visit_tab(u, s):
    editable = auth.has(u, "attendance") and (auth.is_full(u) or s.get("class_id") in auth.my_class_ids(u))
    form = dbc.Card(dbc.CardBody([
        dbc.Row([
            ui.field("날짜", dbc.Input(id="vs-date", type="date", value=sv.today().isoformat()), md=4, width=6),
            ui.field("방법", dbc.Select(id="vs-method", options=ui.list_opts(VISIT_METHODS), value="전화"), md=4, width=6),
            ui.field("내용", dbc.Textarea(id="vs-content", rows=2), md=12),
            ui.field("기도제목", dbc.Input(id="vs-prayer"), md=12),
            ui.field("비공개 메모 (교역자·작성자만 열람)", dbc.Input(id="vs-private"), md=12),
        ]),
        dbc.Checkbox(id="vs-excused", label="특이사항(결석 사유) 확인됨 → 결석 알림 해제", value=False, className="mb-2"),
        dbc.Button("심방 기록 추가", id="vs-add", color="primary", size="sm"), html.Div(id="vs-msg", className="mt-2"),
    ]), className="bg-light mb-3") if editable else None
    return html.Div([form, html.Div(id="vs-list", children=_visit_list(u, s["id"]))])


def _visit_list(u, sid):
    vs = sorted(store.find("visits", student_id=sid), key=lambda v: v["date"], reverse=True)
    items = []
    for v in vs:
        show_private = auth.is_full(u) or v.get("by") == u["name"]
        items.append(dbc.Card(dbc.CardBody([
            html.Div([html.B(v["date"]), ui.badge(v["method"], "light", "text-dark ms-2"),
                      ui.badge("사유 확인", "success") if v.get("excused") == "Y" else None,
                      html.Span(v.get("by", ""), className="small-muted ms-auto")], className="d-flex align-items-center"),
            html.Div(v.get("content", ""), className="mt-1", style={"whiteSpace": "pre-wrap"}),
            html.Div(["🙏 ", v["prayer"]], className="small mt-1") if v.get("prayer") else None,
            html.Div(["🔒 ", v["private_memo"]], className="small text-danger mt-1")
            if show_private and v.get("private_memo") else None,
        ]), className="mb-2 shadow-sm"))
    return items or [html.Div("심방 기록이 없습니다.", className="text-muted small")]


def _history_tab(s):
    cn = sv.class_name_map()
    hs = sorted(store.find("class_history", student_id=s["id"]), key=lambda h: h["created_at"], reverse=True)
    rows = [[h["date"], cn.get(h["from_class_id"], "-"), cn.get(h["to_class_id"], "-"), h["reason"], h["by"]] for h in hs]
    return ui.table(["날짜", "이전 반", "이동 반", "사유", "처리자"], rows) if rows else html.Div("이동 이력이 없습니다.", className="text-muted small")


@callback(Output("sd-photo-img", "src"), Output("sd-photo-id", "data"), Output("sd-msg", "children", allow_duplicate=True),
          Input("sd-photo", "contents"), State("sd-photo", "filename"), State("sd-id", "data"),
          prevent_initial_call=True)
def upload_photo(contents, filename, sid):
    u = auth.current_user()
    if not contents:
        raise PreventUpdate
    if sid != "new" and not auth.can_edit_student(u, store.get("students", sid)):
        raise PreventUpdate
    try:
        fid = sv.save_upload(contents, filename or "photo.jpg", "photo", image=True)
    except Exception as e:
        return no_update, no_update, ui.note(f"사진 업로드 실패: {e}", "danger", 10000)
    if sid != "new":
        sv.update_student(sid, {"photo_file_id": fid})
        sv.audit(u, "사진변경", "students", sid)
    return f"/file/{fid}", fid, ui.note("사진을 올렸습니다." + (" 저장 버튼을 눌러 등록을 마치세요." if sid == "new" else ""))


FORM_KEYS = ["name", "gender", "birth", "class", "status", "baptism", "phone", "school", "grade", "father_name",
             "father_phone", "mother_name", "mother_phone", "address", "note", "registered_at", "consent",
             "consent_date", "consent_guardian"]


@callback(Output("sd-msg", "children"), Output("sd-loc", "href"),
          Input("sd-save", "n_clicks"), State("sd-id", "data"), State("sd-photo-id", "data"),
          *[State(f"sd-{k}", "value") for k in FORM_KEYS], prevent_initial_call=True)
def save(n, sid, photo, *vals):
    if not n:
        raise PreventUpdate
    u = auth.current_user()
    v = dict(zip(FORM_KEYS, vals))
    if not (v["name"] or "").strip():
        return ui.note("이름을 입력하세요.", "danger"), no_update
    consent = v.pop("consent") or []
    new_class = v.pop("class") or ""
    data = {k: (val or "").strip() if isinstance(val, str) else (val or "") for k, val in v.items()}
    data["consent_privacy"] = "Y" if "privacy" in consent else "N"
    data["consent_photo"] = "Y" if "photo" in consent else "N"
    data["updated_at"] = now_str()
    dept = auth.current_dept_id(u)
    if sid == "new":
        if not auth.has(u, "students_edit"):
            return ui.denied(), no_update
        if not auth.is_full(u) and new_class not in auth.my_class_ids(u):
            return ui.note("담당 반 학생만 등록할 수 있습니다.", "danger"), no_update
        data.update({"dept_id": dept, "year": auth.current_year(), "class_id": new_class, "photo_file_id": photo or ""})
        row = store.insert("students", data)
        sv.link_students(dept)
        sv.audit(u, "학생등록", "students", row["id"], row["name"])
        return no_update, f"/students/{row['id']}"
    s = store.get("students", sid)
    if not auth.can_edit_student(u, s):
        return ui.denied(), no_update
    if data["status"] in ("졸업", "이동") and s.get("status") not in ("졸업", "이동"):
        data["left_at"] = sv.today().isoformat()
    sv.update_student(sid, data)
    sv.link_students(s["dept_id"])
    msg = "저장했습니다."
    if new_class != s.get("class_id") and auth.is_full(u):
        sv.move_students(u, [sid], new_class, "개별 반 이동")
        msg += " 반 이동 이력이 기록되었습니다."
    sv.audit(u, "학생수정", "students", sid, s["name"])
    return ui.note(msg), no_update


@callback(Output("sd-loc", "href", allow_duplicate=True), Input("sd-del", "submit_n_clicks"), State("sd-id", "data"),
          prevent_initial_call=True)
def delete(n, sid):
    u = auth.current_user()
    if not n or not auth.is_full(u):
        raise PreventUpdate
    s = store.get("students", sid)
    if not s:
        raise PreventUpdate
    store.delete_many("attendance", [r["id"] for r in store.find("attendance", student_id=sid)])
    store.delete_many("visits", [r["id"] for r in store.find("visits", student_id=sid)])
    store.delete_many("newcomers", [r["id"] for r in store.find("newcomers", student_id=sid)])
    store.delete_many("group_members", [r["id"] for r in store.find("group_members", student_id=sid)])
    store.delete_many("team_attendance", [r["id"] for r in store.find("team_attendance", student_id=sid)])
    # 가운데 학년도를 지워도 앞뒤 학년도의 같은 학생은 계속 이어지게
    others = [r for _, r in sv.linked_students(s)]
    accounts = sv.student_accounts([sid])
    if others:  # 다른 학년도 기록이 남아 있으면 로그인 계정은 그쪽으로 이어 둠
        store.update_many("staff", [(a["id"], {"student_id": others[-1]["id"]}) for a in accounts])
    else:
        store.delete_many("staff", [a["id"] for a in accounts])
    store.update_many("students", [(r["id"], {"prev_id": s.get("prev_id", "")})
                                   for r in store.find("students", prev_id=sid)])
    store.delete("students", sid)
    sv.delete_photo_if_unused(s.get("photo_file_id"))
    sv.audit(u, "학생삭제", "students", sid, s["name"])
    return "/students"


@callback(Output("vs-list", "children"), Output("vs-msg", "children"),
          Input("vs-add", "n_clicks"), State("sd-id", "data"), State("vs-date", "value"), State("vs-method", "value"),
          State("vs-content", "value"), State("vs-prayer", "value"), State("vs-private", "value"),
          State("vs-excused", "value"), prevent_initial_call=True)
def add_visit(n, sid, d, method, content, prayer, private, excused):
    if not n:
        raise PreventUpdate
    u = auth.current_user()
    s = store.get("students", sid)
    if not (auth.has(u, "attendance") and (auth.is_full(u) or s.get("class_id") in auth.my_class_ids(u))):
        return no_update, ui.note("권한이 없습니다.", "danger")
    if not d:
        return no_update, ui.note("날짜를 입력하세요.", "danger")
    store.insert("visits", {"student_id": sid, "date": d, "method": method, "content": content or "",
                            "prayer": prayer or "", "private_memo": private or "",
                            "excused": "Y" if excused else "N", "by": u["name"]})
    sv.audit(u, "심방기록", "visits", sid, s["name"])
    return _visit_list(u, sid), ui.note("심방 기록을 추가했습니다.")
