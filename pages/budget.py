import io

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from dash import ALL, Input, Output, State, callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str
from data.schema import EXPENSE_KINDS, EXPENSE_WAITING

dash.register_page(__name__, path="/budget", title="예산 관리", name="예산")


KIND_OPTS = [{"label": "해당 없음", "value": "-"}] + [
    {"label": k + (f" ({d})" if d else ""), "value": k} for k, d in EXPENSE_KINDS.items()]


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
                 ui.field("예산액(원)", dbc.Input(id="bi-amount", type="number"), md=4, width=12),
                 ui.field("행사 일시 (행사만)", dbc.Input(id="bi-date", placeholder="예: 7월 24일 ~ 26일"), md=5, width=12),
                 ui.field("세부내용 (산출 근거 등)", dbc.Textarea(id="bi-note", rows=2), md=7, width=12)]),
        dbc.Button("항목 추가", id="bi-add", size="sm", color="primary"),
    ]), className="mb-3 bg-light") if auth.has(u, "budget_edit") else None
    exp_form = dbc.Card(dbc.CardBody([
        html.Div("예산 집행 등록 (1차 회계 · 2차 부장집사 승인 후 반영)", className="fw-bold mb-2"),
        dbc.Row([ui.field("사용일", dbc.Input(id="ex-date", type="date", value=sv.today().isoformat()), md=3, width=6),
                 ui.field("예산 항목", dbc.Select(id="ex-item", options=[]), md=3, width=6),
                 ui.field("세부내역 (행사만)", dbc.Select(id="ex-kind", options=KIND_OPTS, value="-"), md=3, width=12),
                 ui.field("내역(제목)", dbc.Input(id="ex-title", placeholder="예: 중1 반모임 간식"), md=6, width=12),
                 ui.field("금액(원)", dbc.Input(id="ex-amount", type="number"), md=3, width=6),
                 ui.field("참여 인원", dbc.Input(id="ex-people", type="number"), md=3, width=6),
                 ui.field("주요 내용", dbc.Textarea(id="ex-content", rows=2), md=6, width=12)]),
        ui.upload("ex-receipt", "영수증 사진 (카메라로 촬영 가능)", accept="image/*,application/pdf"),
        html.Div(id="ex-fname", className="small text-muted mt-1"),
        dbc.Button("등록", id="ex-add", size="sm", color="primary", className="mt-2"),
    ]), className="mb-3 bg-light") if auth.has(u, "budget_request") else dbc.Select(id="ex-item", options=[], style={"display": "none"})
    actions = [dbc.Button([html.I(className="bi bi-file-earmark-pdf me-1"), "결산서 PDF"], id="bg-print",
                          href=f"/budget/print?year={y}", target="_blank", external_link=True,
                          color="danger", size="sm"),
               dbc.Button([html.I(className="bi bi-file-earmark-excel me-1"), "결산 엑셀"], id="bg-export",
                          color="outline-success", size="sm")] if auth.has(u, "budget_all") else []
    return ui.page("예산·집행 관리", html.Div(id="bg-msg"),
                   dbc.Select(id="bg-year", options=ui.list_opts(years), value=str(y), className="mb-3", style={"maxWidth": "140px"}),
                   html.Div(id="bg-summary"), exp_form, html.Div(id="bg-expenses"), item_form, dcc.Download(id="bg-dl"),
                   actions=actions)


def _data(u, year):
    items, exps = sv.budget_data(auth.current_dept_id(u), year)
    if not auth.has(u, "budget_all"):
        exps = [e for e in exps if auth.owns_expense(u, e)]
    return items, exps


def _note_lines(note):
    return [x.strip() for x in (note or "").replace("\n", " / ").split(" / ") if x.strip()]


def _item_name(b, editable=False):
    """항목명 아래에 세부내용을 작게 (줄바꿈이나 ' / ' 로 나뉜 것은 줄을 바꿔서). editable 이면 펼쳐서 바로 수정"""
    lines = _note_lines(b.get("note"))
    edit = html.Details([
        html.Summary("세부내용 수정" if lines else "세부내용 입력", className="small text-primary"),
        dbc.Textarea(id={"type": "bi-note-set", "id": b["id"]}, value="\n".join(lines), debounce=True, size="sm",
                     submit_on_enter=False,  # Enter 는 저장이 아니라 줄바꿈
                     rows=max(3, len(lines) + 1), placeholder="한 줄에 하나씩 적으세요"),
        html.Div("칸 밖을 누르면 저장됩니다.", className="small-muted"),
    ], className="mt-1") if editable else None
    return html.Div([html.Div(b["name"], className="fw-bold" if lines else None),
                     *[html.Div("· " + x, className="small-muted") for x in lines], edit],
                    style={"minWidth": "220px", "whiteSpace": "normal"} if lines or editable else None)


def _expense_row(u, e, names):
    btns = []
    if auth.can_approve_expense(u, e):
        btns += [dbc.Button("1차 승인" if e["status"] == "요청" else "2차 승인", id={"type": "ex-ok", "id": e["id"]}, size="sm", color="success", className="me-1 py-0"),
                 dbc.Button("반려", id={"type": "ex-no", "id": e["id"]}, size="sm", color="outline-secondary", className="me-1 py-0")]
    if auth.is_full(u) or (auth.owns_expense(u, e) and e["status"] == "요청"):
        btns.append(dbc.Button("삭제", id={"type": "ex-del", "id": e["id"]}, size="sm", color="link", className="text-danger p-0"))
    kind = e.get("kind") or ""
    return [
        e["date"], names.get(e["item_id"], "-"),
        dbc.Select(id={"type": "ex-kind-set", "id": e["id"]}, value=kind or "-", size="sm", style={"width": "110px"},
                   options=ui.list_opts(EXPENSE_KINDS) + [{"label": "미선택", "value": "-"}])
        if auth.has(u, "budget_edit") else kind or "-",
        html.Div([e["title"], html.Div(e["content"], className="small-muted") if e.get("content") else None],
                 className="expense-title"),
        f"{sv.to_int(e['amount']):,}", e.get("participants") or "-",
        ui.badge({"요청": "회계 승인 대기", "1차승인": "부장 승인 대기"}.get(e["status"], e["status"]),
                 {"승인": "success", "반려": "secondary", "1차승인": "info"}.get(e["status"], "warning")),
        f"{e.get('requested_by') or '-'} / {e.get('first_approved_by') or '-'} / {e.get('approved_by') or '-'}",
        html.A([html.I(className="bi bi-receipt me-1"), "보기"], href=f"/file/{e['receipt_file_id']}", target="_blank")
        if e.get("receipt_file_id") else html.Span("없음", className="text-danger"),
        html.Div(btns)]


@callback(Output("bg-summary", "children"), Output("bg-expenses", "children"), Output("ex-item", "options"),
          Input("bg-year", "value"), Input("bg-msg", "children"))
def render(year, _):
    u = auth.current_user()
    if not auth.has(u, "budget"):
        raise PreventUpdate
    items, exps = _data(u, year)
    names = {b["id"]: f"{b.get('category', '')} · {b['name']}" for b in items}
    others = {b["id"] for b in items if b.get("other_year")}  # 다른 해 항목은 새 집행에 고를 수 없음
    summary = None
    if auth.has(u, "budget_all"):
        rows, tb, ts = [], 0, 0
        for b in items:
            spent = sum(sv.to_int(e["amount"]) for e in exps if e["item_id"] == b["id"] and e["status"] == "승인")
            amt = sv.to_int(b["amount"])
            tb += amt
            ts += spent
            rows.append([b.get("category", ""), _item_name(b, auth.has(u, "budget_edit") and not b.get("other_year")),
                         dbc.Input(id={"type": "bi-date-set", "id": b["id"]}, value=b.get("event_date") or "", debounce=True,
                                   placeholder=sv.item_event_date(b) or "행사만 입력", size="sm", style={"minWidth": "130px"})
                         if auth.has(u, "budget_edit") else sv.item_event_date(b), f"{amt:,}", f"{spent:,}", f"{amt - spent:,}",
                         f"{round(100 * spent / amt)}%" if amt else "-",
                         dbc.Button("×", id={"type": "bi-del", "id": b["id"]}, size="sm", color="link", className="text-danger p-0")
                         if auth.has(u, "budget_edit") and not b.get("other_year") else ""])
        rows.append([html.B("합계"), "", "", html.B(f"{tb:,}"), html.B(f"{ts:,}"), html.B(f"{tb - ts:,}"),
                     f"{round(100 * ts / max(1, tb))}%", ""])
        pend = sum(sv.to_int(e["amount"]) for e in exps if e["status"] in EXPENSE_WAITING)
        summary = dbc.Card(dbc.CardBody([html.Div(f"{year}년 예산 현황 (승인 대기 {pend:,}원)", className="fw-bold mb-2"),
                                         ui.table(["분류", "항목", "행사 일시", "예산", "집행", "잔액", "집행률", ""], rows, "budget-table")]),
                           className="mb-3 shadow-sm")
    total = sum(sv.to_int(e["amount"]) for e in exps if e["status"] == "승인")
    rows = [_expense_row(u, e, names) for e in reversed(exps)]
    if rows:
        rows.append([html.B("승인 합계"), "", "", "", html.B(f"{total:,}"), "", "", "", "", ""])
    exp_view = html.Div([
        html.Div([html.H6("집행 내역", className="fw-bold mb-0"),
                  dbc.Button([html.I(className="bi bi-file-earmark-excel me-1"), "엑셀 다운로드"], id="ex-export",
                             color="outline-success", size="sm", disabled=not exps)],
                 className="d-flex justify-content-between align-items-center mb-2"),
        ui.table(["사용일", "예산 항목", "세부내역", "내역", "금액(원)", "인원", "상태", "등록 / 1차 / 2차", "영수증", ""],
                 rows, "expense-table") if rows else dbc.Alert("집행 내역이 없습니다.", color="light"),
    ], className="mb-3")
    return summary, exp_view, [{"label": v, "value": k} for k, v in names.items()
                               if k not in others]


@callback(Output("ex-fname", "children"), Input("ex-receipt", "filename"), prevent_initial_call=True)
def fname(f):
    return f"선택한 파일: {f}" if f else ""


@callback(Output("bg-msg", "children"), Input("bi-add", "n_clicks"), State("bg-year", "value"), State("bi-cat", "value"),
          State("bi-name", "value"), State("bi-amount", "value"), State("bi-date", "value"), State("bi-note", "value"),
          prevent_initial_call=True)
def add_item(n, year, cat, name, amount, event_date, note):
    u = auth.current_user()
    if not n or not auth.has(u, "budget_edit"):
        raise PreventUpdate
    if not (name or "").strip() or not amount:
        return ui.note("항목명과 금액을 입력하세요.", "danger")
    store.insert("budget_items", {"dept_id": auth.current_dept_id(u), "year": year, "category": cat or "",
                                  "name": name.strip(), "amount": str(sv.to_int(amount)),
                                  "event_date": (event_date or "").strip(), "note": (note or "").strip()})
    sv.audit(u, "예산항목추가", "budget_items", "", f"{name} {amount}")
    return ui.note("예산 항목을 추가했습니다.")


@callback(Output("bg-msg", "children", allow_duplicate=True), Input("ex-add", "n_clicks"), State("bg-year", "value"),
          State("ex-date", "value"), State("ex-item", "value"), State("ex-title", "value"), State("ex-amount", "value"),
          State("ex-people", "value"), State("ex-content", "value"), State("ex-receipt", "contents"),
          State("ex-receipt", "filename"), State("ex-kind", "value"), prevent_initial_call=True)
def add_expense(n, year, d, item, title, amount, people, content, receipt, rname, kind):
    u = auth.current_user()
    if not n or not auth.has(u, "budget_request"):
        raise PreventUpdate
    if not d or not item or not (title or "").strip() or not amount:
        return ui.note("사용일, 예산 항목, 내역, 금액을 입력하세요.", "danger")
    b = store.get("budget_items", item)
    if not b or b.get("dept_id") != auth.current_dept_id(u):
        return ui.note("예산 항목을 다시 선택하세요.", "danger")
    fid = ""
    if receipt:
        try:
            fid = sv.save_upload(receipt, f"영수증_{d}_{rname or 'receipt.jpg'}", "receipt")
        except Exception as e:
            return ui.note(f"영수증 업로드 실패: {e}", "danger", 10000)
    first = u.get("role") == "accountant"  # 회계가 직접 등록한 것은 1차 승인까지 된 것으로 봄
    store.insert("expenses", {"dept_id": auth.current_dept_id(u), "year": d[:4], "date": d, "item_id": item,
                              "kind": kind if kind in EXPENSE_KINDS else "",
                              "title": title.strip(), "amount": str(sv.to_int(amount)), "participants": str(people or ""),
                              "content": content or "", "receipt_file_id": fid, "status": "1차승인" if first else "요청",
                              "requested_by": u["name"], "requested_id": u["id"],
                              "first_approved_by": u["name"] if first else "",
                              "first_approved_at": now_str() if first else ""})
    sv.audit(u, "예산집행등록", "expenses", "", f"{title} {amount}")
    return ui.note("집행 내역을 등록했습니다." + (" 부장집사" if first else " 회계 1차, 부장집사 2차") + " 승인 후 예산에 반영됩니다.")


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
        if not auth.can_approve_expense(u, e):
            return ui.note("지금 승인할 차례가 아니거나 이미 처리된 내역입니다.", "warning")
        if t["type"] == "ex-no":
            st, ch = "반려", {"status": "반려", "approved_by": u["name"], "approved_at": now_str()}
        elif e["status"] == "요청":
            st, ch = "1차승인", {"status": "1차승인", "first_approved_by": u["name"], "first_approved_at": now_str()}
        else:
            st, ch = "승인", {"status": "승인", "approved_by": u["name"], "approved_at": now_str()}
        store.update("expenses", e["id"], ch)
        sv.audit(u, f"예산{st}", "expenses", e["id"], e["title"])
        return ui.note(f"'{e['title']}' " + {"1차승인": "1차 승인했습니다. 부장집사 승인을 기다립니다.",
                                              "승인": "최종 승인했습니다.", "반려": "반려했습니다."}[st])
    if not (auth.is_full(u) or (auth.owns_expense(u, e) and e["status"] == "요청")):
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
    det = _detail_rows(items, exps)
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


def _detail_rows(items, exps):
    by_id = {b["id"]: b for b in items}
    return [{"사용일": e["date"], "월": e["date"][:7], "분류": by_id.get(e["item_id"], {}).get("category", ""),
             "항목": by_id.get(e["item_id"], {}).get("name", ""), "세부내역": e.get("kind") or "", "내역": e["title"],
             "금액": sv.to_int(e["amount"]), "참여인원": sv.to_int(e.get("participants")) or "", "내용": e.get("content"),
             "상태": e["status"], "등록": e.get("requested_by"), "1차승인": e.get("first_approved_by"), "승인": e.get("approved_by"),
             "영수증": "있음" if e.get("receipt_file_id") else "없음"} for e in exps]


def expense_workbook(dept_name, year, rows):
    """집행 내역 표 한 장짜리 엑셀 (인쇄하면 A4 가로 한 폭)"""
    cols = {"번호": 6, "사용일": 12, "분류": 12, "항목": 20, "세부내역": 10, "내역": 28, "금액": 13, "참여인원": 9,
            "내용": 32, "상태": 8, "등록": 10, "1차승인": 10, "승인": 10, "영수증": 8}
    wb = Workbook()
    ws = wb.active
    ws.title = "집행 내역"
    line = Side(style="thin", color="999999")
    ws.append([f"{year}년 {dept_name} 예산 집행 내역"])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cols))
    ws["A1"].font = Font(bold=True, size=15)
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.append([])
    ws.append(["금액(원)" if c == "금액" else c for c in cols])
    for i, r in enumerate(rows, 1):
        ws.append([i if c == "번호" else r[c] for c in cols])
    for st in ("승인", "요청"):
        s = sum(r["금액"] for r in rows if (r["상태"] == st if st == "승인" else r["상태"] in EXPENSE_WAITING))
        if st == "승인" or s:
            ws.append(["승인 합계" if st == "승인" else "승인 대기"] + [None] * 5 + [s] + [None] * 7)
            ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=6)
    last = 3 + len(rows)
    for row in ws.iter_rows(min_row=3):
        for c, name in zip(row, cols):
            if c.data_type == "f":  # '=' 로 시작하는 입력이 수식으로 실행되지 않게
                c.data_type = "s"
            c.border = Border(left=line, right=line, top=line, bottom=line)
            c.alignment = Alignment(vertical="center", wrap_text=name in ("항목", "내역", "내용"),
                                    horizontal=None if name in ("항목", "내역", "금액", "내용") and c.row != 3 else "center")
            if name in ("금액", "참여인원"):
                c.number_format = "#,##0"
            if c.row == 3 or c.row > last:
                c.font = Font(bold=True)
            if c.row == 3:
                c.fill = PatternFill("solid", fgColor="EEF3FA")
    for i, w in enumerate(cols.values(), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{get_column_letter(len(cols))}{last}"
    ws.print_title_rows = "3:3"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@callback(Output("bg-dl", "data", allow_duplicate=True), Input("ex-export", "n_clicks"), State("bg-year", "value"),
          prevent_initial_call=True)
def export_expenses(n, year):
    u = auth.current_user()
    if not n or not auth.has(u, "budget"):
        raise PreventUpdate
    dept = (store.get("departments", auth.current_dept_id(u)) or {}).get("name", "")
    data = expense_workbook(dept, year, _detail_rows(*_data(u, year)))
    sv.audit(u, "집행내역 내보내기", "expenses", "", year)
    return dcc.send_bytes(data, f"{year}_{dept}_예산집행내역.xlsx")


@callback(Output("bg-print", "href"), Input("bg-year", "value"))
def print_href(year):
    return f"/budget/print?year={year}"


@callback(Output("bg-msg", "children", allow_duplicate=True), Input({"type": "ex-kind-set", "id": ALL}, "value"),
          Input({"type": "bi-date-set", "id": ALL}, "value"), Input({"type": "bi-note-set", "id": ALL}, "value"),
          prevent_initial_call=True)
def edit_inline(*_):
    """표에서 바로 고치는 값: 집행의 세부내역, 예산 항목의 행사 일시와 세부내용"""
    u = auth.current_user()
    if not auth.has(u, "budget_edit"):
        raise PreventUpdate
    changed = False
    for t in ctx.triggered:  # 표를 새로 그릴 때도 호출되므로 실제로 바뀐 값만 저장
        key = ctx.triggered_prop_ids.get(t["prop_id"])
        if not key:
            continue
        table, col = {"ex-kind-set": ("expenses", "kind"), "bi-date-set": ("budget_items", "event_date"),
                      "bi-note-set": ("budget_items", "note")}[key["type"]]
        row, value = store.get(table, key["id"]), (t["value"] or "").strip()
        if col == "kind" and value not in EXPENSE_KINDS:
            value = ""
        if not row or row.get("dept_id") != auth.current_dept_id(u) or (row.get(col) or "") == value:
            continue
        if col == "note" and _note_lines(row.get(col)) == _note_lines(value):
            continue  # 줄 나눔 표시만 다르고 내용은 같음
        store.update(table, row["id"], {col: value})
        sv.audit(u, "예산수정", table, row["id"], f"{col}={value}")
        changed = True
    if not changed:
        raise PreventUpdate
    return ui.note("저장했습니다.")
