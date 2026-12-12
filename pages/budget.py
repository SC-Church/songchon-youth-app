import io

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from dash import ALL, Input, Output, State, callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str

dash.register_page(__name__, path="/budget", title="예산 관리", name="예산")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "budget"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("예산 관리", ui.no_dept())
    y = int(auth.current_year())
    years = sorted({b.get("year") for b in store.find("budget_items", dept_id=dept)} | {str(y), str(y + 1)}, reverse=True)
    item_form = dbc.Card(dbc.CardBody([
        html.Div("예산 항목 추가", className="fw-bold mb-2"),
        dbc.Row([ui.field("분류", dbc.Input(id="bi-cat", placeholder="예배/교육/행사/심방"), md=3, width=6),
                 ui.field("항목명", dbc.Input(id="bi-name"), md=5, width=6),
                 ui.field("예산액(원)", dbc.Input(id="bi-amount", type="number"), md=4, width=12)]),
        dbc.Button("항목 추가", id="bi-add", size="sm", color="primary"),
    ]), className="mb-3 bg-light") if auth.has(u, "budget_edit") else None
    exp_form = dbc.Card(dbc.CardBody([
        html.Div("예산 집행 등록" + ("" if auth.has(u, "budget_approve") else " (전도사·부장 승인 후 반영)"), className="fw-bold mb-2"),
        dbc.Row([ui.field("사용일", dbc.Input(id="ex-date", type="date", value=sv.today().isoformat()), md=3, width=6),
                 ui.field("예산 항목", dbc.Select(id="ex-item", options=[]), md=3, width=6),
                 ui.field("내역(제목)", dbc.Input(id="ex-title", placeholder="예: 중1 반모임 간식"), md=6, width=12),
                 ui.field("금액(원)", dbc.Input(id="ex-amount", type="number"), md=3, width=6),
                 ui.field("참여 인원", dbc.Input(id="ex-people", type="number"), md=3, width=6),
                 ui.field("주요 내용", dbc.Textarea(id="ex-content", rows=2), md=6, width=12)]),
        ui.upload("ex-receipt", "영수증 사진 (카메라로 촬영 가능)", accept="image/*,application/pdf"),
        html.Div(id="ex-fname", className="small text-muted mt-1"),
        dbc.Button("등록", id="ex-add", size="sm", color="primary", className="mt-2"),
    ]), className="mb-3 bg-light") if auth.has(u, "budget_request") else dbc.Select(id="ex-item", options=[], style={"display": "none"})
    actions = [dbc.Button([html.I(className="bi bi-file-earmark-excel me-1"), "결산 엑셀"], id="bg-export",
                          color="outline-success", size="sm")] if auth.has(u, "budget_all") else []
    return ui.page("예산·집행 관리", html.Div(id="bg-msg"),
                   dbc.Select(id="bg-year", options=ui.list_opts(years), value=str(y), className="mb-3", style={"maxWidth": "140px"}),
                   html.Div(id="bg-summary"), exp_form, html.Div(id="bg-expenses"), item_form, dcc.Download(id="bg-dl"),
                   actions=actions)


def _data(u, year):
    dept = auth.current_dept_id(u)
    items = sorted([b for b in store.find("budget_items", dept_id=dept) if b.get("year") == year],
                   key=lambda b: (b.get("category", ""), b["name"]))
    exps = [e for e in store.find("expenses", dept_id=dept) if e.get("year") == year]
    if not auth.has(u, "budget_all"):
        exps = [e for e in exps if e.get("requested_by") == u["name"]]
    exps.sort(key=lambda e: e.get("date", ""), reverse=True)
    return items, exps


@callback(Output("bg-summary", "children"), Output("bg-expenses", "children"), Output("ex-item", "options"),
          Input("bg-year", "value"), Input("bg-msg", "children"))
def render(year, _):
    u = auth.current_user()
    if not auth.has(u, "budget"):
        raise PreventUpdate
    items, exps = _data(u, year)
    names = {b["id"]: f"{b.get('category', '')} · {b['name']}" for b in items}
    summary = None
    if auth.has(u, "budget_all"):
        rows, tb, ts = [], 0, 0
        for b in items:
            spent = sum(sv.to_int(e["amount"]) for e in exps if e["item_id"] == b["id"] and e["status"] == "승인")
            amt = sv.to_int(b["amount"])
            tb += amt
            ts += spent
            rows.append([b.get("category", ""), b["name"], f"{amt:,}", f"{spent:,}", f"{amt - spent:,}",
                         f"{round(100 * spent / max(1, amt))}%",
                         dbc.Button("×", id={"type": "bi-del", "id": b["id"]}, size="sm", color="link", className="text-danger p-0")
                         if auth.has(u, "budget_edit") else ""])
        rows.append([html.B("합계"), "", html.B(f"{tb:,}"), html.B(f"{ts:,}"), html.B(f"{tb - ts:,}"),
                     f"{round(100 * ts / max(1, tb))}%", ""])
        pend = sum(sv.to_int(e["amount"]) for e in exps if e["status"] == "요청")
        summary = dbc.Card(dbc.CardBody([html.Div(f"{year}년 예산 현황 (승인 대기 {pend:,}원)", className="fw-bold mb-2"),
                                         ui.table(["분류", "항목", "예산", "집행", "잔액", "집행률", ""], rows)]),
                           className="mb-3 shadow-sm")
    cards = []
    for e in exps:
        color = {"승인": "success", "반려": "secondary"}.get(e["status"], "warning")
        btns = []
        if auth.has(u, "budget_approve") and e["status"] == "요청":
            btns += [dbc.Button("승인", id={"type": "ex-ok", "id": e["id"]}, size="sm", color="success", className="me-1"),
                     dbc.Button("반려", id={"type": "ex-no", "id": e["id"]}, size="sm", color="outline-secondary", className="me-1")]
        if auth.is_full(u) or (e.get("requested_by") == u["name"] and e["status"] == "요청"):
            btns.append(dbc.Button("삭제", id={"type": "ex-del", "id": e["id"]}, size="sm", color="link", className="text-danger"))
        cards.append(dbc.Card(dbc.CardBody([
            html.Div([html.B(e["title"]), html.Span(f"{sv.to_int(e['amount']):,}원", className="fw-bold ms-auto")],
                     className="d-flex"),
            html.Div([ui.badge(e["status"], color), html.Span(f"{e['date']} · {names.get(e['item_id'], '-')} · 참여 {e.get('participants') or '-'}명"
                                                             f" · {e.get('requested_by', '')}", className="small-muted")]),
            html.Div(e.get("content", ""), className="small mt-1") if e.get("content") else None,
            html.Div([html.A([html.I(className="bi bi-receipt me-1"), "영수증"], href=f"/file/{e['receipt_file_id']}",
                             target="_blank", className="small me-3") if e.get("receipt_file_id") else
                      html.Span("영수증 없음", className="small text-danger me-3"),
                      html.Span(f"승인: {e['approved_by']}", className="small-muted") if e.get("approved_by") else None],
                     className="mt-1"),
            html.Div(btns, className="mt-2") if btns else None,
        ]), className="mb-2 shadow-sm"))
    exp_view = html.Div([html.H6("집행 내역", className="fw-bold"), *(cards or [dbc.Alert("집행 내역이 없습니다.", color="light")])],
                        className="mb-3")
    return summary, exp_view, [{"label": v, "value": k} for k, v in names.items()]


@callback(Output("ex-fname", "children"), Input("ex-receipt", "filename"), prevent_initial_call=True)
def fname(f):
    return f"선택한 파일: {f}" if f else ""


@callback(Output("bg-msg", "children"), Input("bi-add", "n_clicks"), State("bg-year", "value"), State("bi-cat", "value"),
          State("bi-name", "value"), State("bi-amount", "value"), prevent_initial_call=True)
def add_item(n, year, cat, name, amount):
    u = auth.current_user()
    if not n or not auth.has(u, "budget_edit"):
        raise PreventUpdate
    if not (name or "").strip() or not amount:
        return ui.note("항목명과 금액을 입력하세요.", "danger")
    store.insert("budget_items", {"dept_id": auth.current_dept_id(u), "year": year, "category": cat or "",
                                  "name": name.strip(), "amount": str(sv.to_int(amount))})
    sv.audit(u, "예산항목추가", "budget_items", "", f"{name} {amount}")
    return ui.note("예산 항목을 추가했습니다.")


@callback(Output("bg-msg", "children", allow_duplicate=True), Input("ex-add", "n_clicks"), State("bg-year", "value"),
          State("ex-date", "value"), State("ex-item", "value"), State("ex-title", "value"), State("ex-amount", "value"),
          State("ex-people", "value"), State("ex-content", "value"), State("ex-receipt", "contents"),
          State("ex-receipt", "filename"), prevent_initial_call=True)
def add_expense(n, year, d, item, title, amount, people, content, receipt, rname):
    u = auth.current_user()
    if not n or not auth.has(u, "budget_request"):
        raise PreventUpdate
    if not d or not item or not (title or "").strip() or not amount:
        return ui.note("사용일, 예산 항목, 내역, 금액을 입력하세요.", "danger")
    fid = ""
    if receipt:
        try:
            fid = sv.save_upload(receipt, f"영수증_{d}_{rname or 'receipt.jpg'}", "receipt")
        except Exception as e:
            return ui.note(f"영수증 업로드 실패: {e}", "danger", 10000)
    auto = auth.has(u, "budget_approve")
    store.insert("expenses", {"dept_id": auth.current_dept_id(u), "year": d[:4], "date": d, "item_id": item,
                              "title": title.strip(), "amount": str(sv.to_int(amount)), "participants": str(people or ""),
                              "content": content or "", "receipt_file_id": fid, "status": "승인" if auto else "요청",
                              "requested_by": u["name"], "approved_by": u["name"] if auto else "",
                              "approved_at": now_str() if auto else ""})
    sv.audit(u, "예산집행등록", "expenses", "", f"{title} {amount}")
    return ui.note("집행 내역을 등록했습니다." + ("" if auto else " 승인 후 예산에 반영됩니다."))


@callback(Output("bg-msg", "children", allow_duplicate=True), Input({"type": "ex-ok", "id": ALL}, "n_clicks"),
          Input({"type": "ex-no", "id": ALL}, "n_clicks"), Input({"type": "ex-del", "id": ALL}, "n_clicks"),
          Input({"type": "bi-del", "id": ALL}, "n_clicks"), prevent_initial_call=True)
def actions(*_):
    u = auth.current_user()
    t = ctx.triggered_id
    if not t or not ctx.triggered or not ctx.triggered[0]["value"]:
        raise PreventUpdate
    if t["type"] == "bi-del":
        if not auth.has(u, "budget_edit"):
            raise PreventUpdate
        if store.find("expenses", item_id=t["id"]):
            return ui.note("집행 내역이 있는 항목은 삭제할 수 없습니다.", "warning")
        store.delete("budget_items", t["id"])
        return ui.note("예산 항목을 삭제했습니다.")
    e = store.get("expenses", t["id"])
    if not e:
        raise PreventUpdate
    if t["type"] in ("ex-ok", "ex-no"):
        if not auth.has(u, "budget_approve"):
            raise PreventUpdate
        st = "승인" if t["type"] == "ex-ok" else "반려"
        store.update("expenses", e["id"], {"status": st, "approved_by": u["name"], "approved_at": now_str()})
        sv.audit(u, f"예산{st}", "expenses", e["id"], e["title"])
        return ui.note(f"'{e['title']}' {st} 처리했습니다.")
    if not (auth.is_full(u) or (e.get("requested_by") == u["name"] and e["status"] == "요청")):
        raise PreventUpdate
    if e.get("receipt_file_id"):
        store.delete_file(e["receipt_file_id"])
    store.delete("expenses", e["id"])
    sv.audit(u, "예산집행삭제", "expenses", e["id"], e["title"])
    return ui.note("삭제했습니다.")


@callback(Output("bg-dl", "data"), Input("bg-export", "n_clicks"), State("bg-year", "value"), prevent_initial_call=True)
def export(n, year):
    u = auth.current_user()
    if not n or not auth.has(u, "budget_all"):
        raise PreventUpdate
    items, exps = _data(u, year)
    names = {b["id"]: b for b in items}
    summ = []
    for b in items:
        spent = sum(sv.to_int(e["amount"]) for e in exps if e["item_id"] == b["id"] and e["status"] == "승인")
        summ.append({"분류": b.get("category"), "항목": b["name"], "예산": sv.to_int(b["amount"]), "집행": spent,
                     "잔액": sv.to_int(b["amount"]) - spent})
    det = [{"사용일": e["date"], "월": e["date"][:7], "항목": names.get(e["item_id"], {}).get("name", ""), "내역": e["title"],
            "금액": sv.to_int(e["amount"]), "참여인원": e.get("participants"), "내용": e.get("content"), "상태": e["status"],
            "등록": e.get("requested_by"), "승인": e.get("approved_by"), "영수증": "있음" if e.get("receipt_file_id") else "없음"}
           for e in sorted(exps, key=lambda e: e["date"])]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pd.DataFrame(summ or [{"안내": "예산 항목 없음"}]).to_excel(xw, sheet_name="항목별 결산", index=False)
        df = pd.DataFrame(det)
        if len(df):
            df[df["상태"] == "승인"].pivot_table(index="월", columns="항목", values="금액", aggfunc="sum", fill_value=0,
                                              margins=True, margins_name="합계").to_excel(xw, sheet_name="월별 집행")
            df.to_excel(xw, sheet_name="집행 내역", index=False)
    sv.audit(u, "결산 내보내기", "expenses", "", year)
    return dcc.send_bytes(buf.getvalue(), f"예산결산_{year}.xlsx")
