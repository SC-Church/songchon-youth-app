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
from data.schema import ATTENDANCE_STATUS, PRESENT_STATUS

dash.register_page(__name__, path="/stats", title="출석 통계", name="통계")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "stats"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("출석 통계", ui.no_dept())
    year = auth.current_year()
    start, end = sv.year_range(dept, year)
    return ui.page(f"{year}학년도 출석 통계", dbc.Row([
        dbc.Col(dbc.Input(id="st-start", type="date", value=start), xs=6, md=3),
        dbc.Col(dbc.Input(id="st-end", type="date", value=end), xs=6, md=3),
        dbc.Col(dbc.Select(id="st-class", options=ui.opts(auth.visible_classes(u, dept), empty="전체 반"), value=""), xs=12, md=3),
    ], className="g-2 mb-3"), html.Div(id="st-body"), dcc.Download(id="st-dl"),
        actions=[dbc.Button([html.I(className="bi bi-file-earmark-excel me-1"), "엑셀(출석부)"], id="st-export",
                            color="outline-success", size="sm")])


def _data(u, start, end, cid):
    dept = auth.current_dept_id(u)
    classes = auth.visible_classes(u, dept, include_inactive=True)
    if cid:
        classes = [c for c in classes if c["id"] == cid]
    cids = {c["id"] for c in classes}
    students = [s for s in sv.visible_students(u, dept, include_left=True)]
    return dept, classes, cids, students


@callback(Output("st-body", "children"), Input("st-start", "value"), Input("st-end", "value"), Input("st-class", "value"))
def render(start, end, cid):
    u = auth.current_user()
    if not start or not end:
        raise PreventUpdate
    dept, classes, cids, students = _data(u, start, end, cid)
    cs = sv.class_stats(dept, start, end, cids)
    crow = []
    for c in classes:
        x = cs.get(c["id"])
        if not x and c.get("active") == "N":
            continue
        enrolled = len([s for s in students if s.get("class_id") == c["id"] and s.get("status") not in ("졸업", "이동")])
        weeks = len(x["dates"]) if x else 0
        avg = round(x["present"] / weeks, 1) if x and weeks else 0
        rate = round(100 * x["present"] / max(1, x["total"])) if x else 0
        crow.append([c["name"] + (" (합쳐짐)" if c.get("active") == "N" else ""), enrolled, weeks, avg, f"{rate}%"])
    sel = [s for s in students if (not cid or s.get("class_id") == cid)]
    ss = sv.student_stats({s["id"] for s in sel}, start, end)
    cn = sv.class_name_map()
    srow = []
    for s in sorted(sel, key=lambda s: (cn.get(s.get("class_id"), ""), s["name"])):
        x = ss.get(s["id"], {})
        tot = x.get("total", 0)
        if not tot and s.get("status") in ("졸업", "이동"):
            continue
        pres = sum(x.get(k, 0) for k in PRESENT_STATUS)
        srow.append([html.A(s["name"], href=f"/students/{s['id']}"), cn.get(s.get("class_id"), "")]
                    + [x.get(k, 0) for k in ATTENDANCE_STATUS] + [f"{round(100 * pres / max(1, tot))}%"])
    return [html.H6("반별 통계", className="fw-bold"), ui.table(["반", "재적", "기록 주수", "평균 출석", "출석률"], crow, "mb-4"),
            html.H6("학생별 통계", className="fw-bold"), ui.table(["이름", "반"] + ATTENDANCE_STATUS + ["출석률"], srow)]


@callback(Output("st-dl", "data"), Input("st-export", "n_clicks"), State("st-start", "value"), State("st-end", "value"),
          State("st-class", "value"), prevent_initial_call=True)
def export(n, start, end, cid):
    u = auth.current_user()
    if not n or not auth.has(u, "stats"):
        raise PreventUpdate
    dept, classes, cids, students = _data(u, start, end, cid)
    cn = sv.class_name_map()
    sid = {s["id"]: s for s in students}
    recs = [r for r in store.all("attendance") if r["dept_id"] == dept and start <= r["date"] <= end
            and r["class_id"] in cids and r["student_id"] in sid]
    df = pd.DataFrame([{"반": cn.get(r["class_id"], ""), "이름": sid[r["student_id"]]["name"], "날짜": r["date"],
                        "출석": r["status"]} for r in recs])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        if len(df):
            pv = df.pivot_table(index=["반", "이름"], columns="날짜", values="출석", aggfunc="first").fillna("")
            pv.to_excel(xw, sheet_name="출석부")
            cnt = df.assign(n=1).pivot_table(index=["반", "이름"], columns="출석", values="n", aggfunc="sum").fillna(0)
            cnt.to_excel(xw, sheet_name="학생별")
            df.to_excel(xw, sheet_name="원본", index=False)
        else:
            pd.DataFrame({"안내": ["기간 내 출석 기록이 없습니다."]}).to_excel(xw, index=False)
    sv.audit(u, "출석통계 내보내기", "attendance", "", f"{start}~{end}")
    return dcc.send_bytes(buf.getvalue(), f"출석부_{auth.current_year()}학년도_{start}_{end}.xlsx")
