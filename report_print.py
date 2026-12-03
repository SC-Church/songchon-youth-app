"""예배 보고서 인쇄용(A4) HTML. 브라우저 인쇄 → 'PDF로 저장'으로 PDF를 만듭니다.

서버에서 PDF를 직접 만들려면 한글 글꼴이 필요해서(Render 무료 서버에 없음) 브라우저 인쇄를 씁니다.
"""
from html import escape

import services as sv

CSS = """
@page { size: A4; margin: 12mm 12mm 10mm; }
* { box-sizing: border-box; }
body { font-family: "Batang", "바탕", "Nanum Myeongjo", "AppleMyungjo", "Noto Serif KR", serif;
       font-size: 10.5pt; color: #000; margin: 0; background: #e9ecef; }
.sheet { width: 186mm; margin: 0 auto; background: #fff; padding: 0; }
@media screen { .sheet { padding: 12mm; width: 210mm; margin: 12px auto; box-shadow: 0 2px 12px rgba(0,0,0,.15); } }
.toolbar { text-align: center; padding: 10px; font-family: sans-serif; font-size: 14px; }
.toolbar button { font-size: 15px; padding: 6px 18px; margin: 0 4px; cursor: pointer; }
@media print { .toolbar { display: none; } body { background: #fff; } }
h1 { text-align: center; font-size: 22pt; letter-spacing: 6px; margin: 4mm 0 6mm; font-weight: 700; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #000; padding: 1px 4px; vertical-align: middle; }
th { font-weight: 700; text-align: center; }
.top { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 3mm; }
.top .date { font-family: monospace, sans-serif; font-size: 11pt; font-weight: 700; padding-bottom: 14mm; }
.sign { width: 96mm; }
.sign td { height: 13mm; text-align: center; }
.sec { font-weight: 700; font-size: 12pt; margin: 2mm 0 0; }
.c { text-align: center; } .r { text-align: right; }
.att td { font-size: 9.5pt; height: 7mm; }
.att .names { font-size: 8.5pt; line-height: 1.25; }
.att .gap { border-top: none; border-bottom: none; width: 3mm; }
.total td { background: #cdd9ec; font-weight: 700; text-align: center; }
.box { border: 1px solid #000; margin-top: 1mm; }
.box .title { text-align: center; font-weight: 700; border-bottom: 1px solid #000; padding: 1px; }
.box .body { min-height: 22mm; padding: 2px 4px; }
.bottom { display: flex; border: 2px solid #000; margin-top: 3mm; min-height: 34mm; }
.bottom > div { flex: 1; padding: 2mm 3mm; }
.bottom > div + div { border-left: 1px solid #000; }
.off { margin: 0 auto; font-size: 11.5pt; }
.off td { border: none; padding: 0 3px; }
"""


def _e(v):
    return escape(str(v if v is not None else ""))


def _with_rowspans(labels):
    """연속된 같은 반명은 합칩니다: [(label, rowspan or 0)]"""
    out, i = [], 0
    while i < len(labels):
        j = i
        while j + 1 < len(labels) and labels[j + 1] == labels[i] and labels[i]:
            j += 1
        out.append((labels[i], j - i + 1))
        out += [(labels[i], 0)] * (j - i)
        i = j + 1
    return out


def render(dept_name, data):
    d = sv.parse_date(data["date"])
    rep = data["report"]
    title_date = f"{d.year}. {d.month:02d}. {d.day:02d}" if d else data["date"]
    file_title = f"{data['date'].replace('-', '')}_{dept_name}_예배보고서"

    staff = data["staff"]
    classes = list(data["classes"])
    if data["newcomer_present"]:
        classes.append({"name": "새친구", "enrolled": "", "present": data["newcomer_present"],
                        "present_names": [], "absent_names": []})
    n = max(len(staff), len(classes), 10)
    spans = _with_rowspans([s["label"] for s in staff])
    rows = []
    for i in range(n):
        cells = []
        if i < len(staff):
            s = staff[i]
            label, span = spans[i]
            if span:
                cells.append(f'<td class="c" rowspan="{span}">{_e(label)}</td>')
            cells.append(f'<td class="c">{_e(s["name"])}</td><td class="c">{_e(s["mark"])}</td>'
                         f'<td class="c">{_e(s["reason"])}</td>')
        else:
            cells.append("<td></td><td></td><td></td><td></td>")
        cells.append('<td class="gap"></td>')
        if i < len(classes):
            c = classes[i]
            cells.append(f'<td class="c">{_e(c["name"])}</td><td class="r">{_e(c["enrolled"])}</td>'
                         f'<td class="r">{_e(c["present"])}</td>'
                         f'<td class="names">{_e(", ".join(c["present_names"]))}</td>'
                         f'<td class="names">{_e(", ".join(c["absent_names"]))}</td>')
        else:
            cells.append("<td></td><td></td><td></td><td></td><td></td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    total = (f'<tr class="total"><td>총원</td><td>{data["staff_total"]}명</td><td>{data["staff_present"]}</td>'
             f'<td>-</td><td class="gap" style="background:#fff"></td><td>계</td><td class="r">{data["enrolled_total"]}</td>'
             f'<td class="r">{data["present_total"]}</td><td></td><td></td></tr>')

    notes = "".join(f"<div>○ {_e(x)}</div>" for x in data["notes"])
    events = "".join(f"<div>- {_e(x)}</div>" for x in data["events"])
    offs = "".join(f'<tr><td>{_e(o["kind"])}</td><td class="r">{o["count"] or ""}{"명:" if o["count"] else ""}</td>'
                   f'<td class="r">{o["amount"]:,}원</td></tr>' for o in data["offerings"])
    if data["offerings"]:
        offs += f'<tr><td class="c">총</td><td></td><td class="r">{data["offering_total"]:,}원</td></tr>'

    scripture = _e(rep.get("scripture", "")).replace("\n", "<br>")
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>{_e(file_title)}</title><style>{CSS}</style></head><body>
<div class="toolbar"><button onclick="window.print()">PDF로 저장 / 인쇄</button>
<button onclick="window.close()">닫기</button><br><small>인쇄 창의 '대상'에서 <b>PDF로 저장</b>을 고르면 PDF 파일이 됩니다.</small></div>
<div class="sheet">
<h1>{_e(dept_name)} 예배 보고서</h1>
<div class="top"><div class="date">{title_date}</div>
<table class="sign"><tr><th>부 장</th><th>담당교역자</th><th>담임목사</th></tr>
<tr><td>{_e(data["head"])}</td><td>{_e(data["pastor"])}</td><td></td></tr></table></div>

<div class="sec">* 예배 현황</div>
<table><colgroup><col style="width:20%"><col style="width:20%"><col style="width:14%"><col></colgroup>
<tr><th>기 &nbsp; &nbsp; 도</th><td class="c">{_e(rep.get("prayer", ""))}</td><th>설 &nbsp; 교</th>
<td class="c">{_e(rep.get("preacher", ""))}</td></tr>
<tr><th>본 &nbsp; &nbsp; 문</th><td class="c">{scripture}</td><th>제 &nbsp; 목</th>
<td class="c">{_e(rep.get("sermon_title", ""))}</td></tr></table>

<div class="sec">* 출결 보고</div>
<table class="att"><colgroup><col style="width:8%"><col style="width:8%"><col style="width:5%"><col style="width:8%">
<col style="width:1%"><col style="width:7%"><col style="width:4.5%"><col style="width:4.5%"><col style="width:27%"><col></colgroup>
<tr><th>반명</th><th>교사</th><th>출결</th><th>결석사유</th><th class="gap"></th><th>반명</th><th>재적</th><th>출석</th>
<th>출석</th><th>결석</th></tr>
{"".join(rows)}{total}</table>

<div class="box"><div class="title">새가족 현황 및 기타 공유사항</div><div class="body">{notes}</div></div>

<div class="bottom"><div><div class="sec" style="margin:0">* 행사 및 계획</div>{events}</div>
<div><table class="off">{offs}</table></div></div>
</div>
<script>if (new URLSearchParams(location.search).get("auto") === "1") window.onload = () => window.print();</script>
</body></html>"""
