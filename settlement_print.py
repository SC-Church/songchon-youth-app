"""결산 세부내역서 인쇄용(A4) HTML. 예배 보고서(report_print.py)처럼 브라우저 인쇄 → 'PDF로 저장'을 씁니다."""
import re
from html import escape

CSS = """
@page { size: A4; margin: 14mm 12mm; }
* { box-sizing: border-box; }
body { font-family: "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", "Nanum Gothic", "Noto Sans KR", "Noto Sans CJK KR", sans-serif;
       font-size: 10.5pt; color: #000; margin: 0; background: #e9ecef; }
.sheet { width: 186mm; margin: 0 auto; background: #fff; }
@media screen { .sheet { padding: 12mm; width: 210mm; margin: 12px auto; box-shadow: 0 2px 12px rgba(0,0,0,.15); }
  [contenteditable] { outline: 1px dashed #9bb4d8; outline-offset: 1px; } }
.toolbar { text-align: center; padding: 10px; font-size: 14px; }
.toolbar button { font-size: 15px; padding: 6px 18px; margin: 0 4px; cursor: pointer; }
.warn { color: #b02a37; }
@media print { .toolbar { display: none; } body { background: #fff; } }
h1 { text-align: center; font-size: 22pt; letter-spacing: 1px; margin: 2mm 0 9mm; font-weight: 700;
     text-decoration: underline; text-decoration-thickness: 1.5px; text-underline-offset: 5px; }
.info { font-weight: 700; font-size: 11.5pt; line-height: 1.9; }
.info .row { display: flex; }
.info .row > div { flex: 1; }
.info .row > .k { flex: 0 0 38mm; }
.info small { font-weight: 400; font-size: 9pt; }
[contenteditable] { display: inline-block; min-width: 9mm; text-align: center; }
.wide { min-width: 30mm; }
table { border-collapse: collapse; width: 100%; margin-top: 1mm; }
td, th { border: 1px solid #000; padding: 3px 8px; }
th { background: #f1f1f1; -webkit-print-color-adjust: exact; print-color-adjust: exact; font-size: 12.5pt; padding: 6px; }
thead { display: table-header-group; }
tbody, tr { break-inside: avoid; }
td.no-top { border-top: none; } td.no-bottom { border-bottom: none; }
.cat { text-align: center; font-weight: 700; }
.item { font-weight: 700; }
.item div { padding-left: 4mm; margin-top: 2mm; }
.r { text-align: right; } .c { text-align: center; }
.sub td { font-weight: 700; }
.total td { font-weight: 700; font-size: 11.5pt; border-top-width: 2px; }
"""


def _e(v):
    return escape(str(v if v is not None else ""))


def _circled(n):
    return chr(0x2460 + n - 1) if n <= 20 else f"({n})"


def _phone(v):
    d = re.sub(r"\D", "", v or "")
    return f"{d[:3]}-{d[3:-4]}-{d[-4:]}" if len(d) in (10, 11) and d.startswith("01") else v


def _edit(v, cls=""):
    return f'<span contenteditable="true" class="{cls}">{_e(v)}</span>'


def _rows(groups):
    """세부항목 하나 = tbody 하나 (쪽이 바뀔 때 항목 중간에서 잘리지 않게).

    '구분' 칸을 전체 rowspan 으로 합치면 쪽 나눔이 깨져서, 항목마다 칸을 두고 사이 선만 지웁니다.
    """
    out = []
    for gi, (cat, items) in enumerate(groups, 1):
        for ii, it in enumerate(items, 1):
            lines = it["lines"] or [("", None)]
            span = len(lines) + 1
            edge = ("" if ii == 1 else " no-top") + ("" if ii == len(items) else " no-bottom")
            label = f"{gi}.{_e(cat)}" if ii == (len(items) + 1) // 2 else ""
            when = f"<div>-일시 {_e(it['date'])}</div>" if it["event"] else ""
            cells = (f'<td class="cat{edge}" rowspan="{span}">{label}</td>'
                     f'<td class="item" rowspan="{span}">{ii}){_e(it["name"])}{when}</td>')
            out.append("<tbody>")
            for li, (text, amount) in enumerate(lines, 1):
                text = f"{_circled(li)} {_e(text)}" if text else "&nbsp;"
                out.append(f'<tr>{cells}<td>{text}</td><td class="r">{f"{amount:,}" if amount else ""}</td></tr>')
                cells = ""
            out.append(f'<tr class="sub"><td class="c">소 &nbsp; 계</td><td class="r">{it["total"]:,}</td></tr></tbody>')
    return "".join(out)


def render(dept_name, d):
    year = _e(d["year"])
    t, s = d["teachers"], d["students"]
    total = t + s if t is not None and s is not None else ""
    warn = (f'<br><small class="warn">세부내역(임대비·행사비·기타)을 고르지 않은 행사 집행 {d["unsorted"]}건은 '
            f"'기타'에 합산했습니다. 예산 화면의 집행 내역 표에서 고를 수 있습니다.</small>") if d["unsorted"] else ""
    rows = _rows(d["groups"]) or '<tbody><tr><td colspan="4" class="c">등록된 예산 항목이 없습니다.</td></tr></tbody>'
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{year}_{_e(dept_name)}_결산세부내역서</title><style>{CSS}</style></head><body>
<div class="toolbar"><button onclick="window.print()">PDF로 저장 / 인쇄</button>
<button onclick="window.close()">닫기</button><br>
<small>인쇄 창의 '대상'에서 <b>PDF로 저장</b>을 고르면 PDF 파일이 됩니다. 점선 칸은 눌러서 고칠 수 있습니다(이번 출력에만 반영).</small>{warn}</div>
<div class="sheet">
<h1>{year}년도 결산 세부내역서</h1>
<div class="info">
<div class="row"><div>{_e(dept_name)}</div><div>{_edit("", "wide")} 사역</div><div>{year}년 예산액: {d["budget"]:,}원</div></div>
<div class="row"><div class="k">조직 구성원</div><div>총 {_edit(total)}명 (교회학교 교사 {_edit(t)}명, 학생 {_edit(s)}명)
<small>※ 평균 출석인원</small></div></div>
<div class="row"><div class="k">회계 담당자</div><div>(이름) {_edit(d["accountant"], "wide")}</div>
<div>(연락처) {_edit(_phone(d["phone"]), "wide")}</div></div>
</div>
<table><colgroup><col style="width:13%"><col style="width:29%"><col><col style="width:17%"></colgroup>
<thead><tr><th>구분</th><th>세부항목</th><th>세부내역</th><th>금액(원)</th></tr></thead>
{rows}<tbody>
<tr class="total"><td colspan="3" class="c">총 &nbsp; 계</td><td class="r">{d["spent"]:,}</td></tr>
<tr class="sub"><td colspan="3" class="c">잔 액 (예산액 - 총계)</td><td class="r">{d["budget"] - d["spent"]:,}</td></tr>
</tbody></table>
</div></body></html>"""
