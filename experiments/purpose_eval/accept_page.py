"""Render the author's acceptance page for one package's agent review (Chinese UI).

Each suggestion (delete, merge, add, fix) shows the cited source lines inline and
an agree / disagree choice; notes are shown for information. Decisions are
exported as JSON and applied by a logged script.
Usage: accept_page.py <package-dir> <draft.json> <review.json> <out.html> [<author-skim.json>]
"""

import html
import json
import re
import sys
from pathlib import Path

from run_fact_table import source_files

SPAN = re.compile(r"^(.+):(\d+)(?:-(\d+))?$")
PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ 审阅验收</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;700&family=IBM+Plex+Mono&display=swap">
<style>
:root{--bg:#F6F7F9;--panel:#FFFFFF;--fg:#18212E;--muted:#5A6676;--line:#D9DEE5;--accent:#2C66A8;--ok:#2F7D62;--no:#B3402B;--code:#F1F3F6}
@media (prefers-color-scheme: dark){:root{--bg:#12171F;--panel:#1A212C;--fg:#E7ECF2;--muted:#A3AFBD;--line:#2E3846;--accent:#7FB0E8;--ok:#7CCBA9;--no:#F0907A;--code:#232C39;color-scheme:dark}}
body{background:var(--bg);color:var(--fg);font-family:'Noto Sans SC','PingFang SC','Microsoft YaHei',sans-serif;font-size:15px;line-height:1.55;margin:0}
.wrap{max-width:1000px;margin:0 auto;padding:24px 20px 60px;display:flex;flex-direction:column;gap:14px}
h1{font-size:24px;margin:0}h2{font-size:17px;margin:18px 0 4px}
.sub{color:var(--muted);margin:0}
.it{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.it.ok{border-left:5px solid var(--ok)}.it.no{border-left:5px solid var(--no)}
.kind{font-size:12px;color:var(--muted);letter-spacing:.5px}
.what{font-weight:700;margin:2px 0}
.why{color:var(--muted);margin:2px 0 6px}
.item{font-size:14px;background:var(--code);border-radius:6px;padding:6px 8px;margin:4px 0}
pre{font:12px/1.4 'IBM Plex Mono',monospace;background:var(--code);border-radius:6px;padding:6px 8px;margin:4px 0;white-space:pre-wrap;overflow-x:auto}
.ch{display:flex;gap:16px;margin-top:6px}
.prev{font-size:13px;color:var(--accent)}
textarea{width:100%;height:40px;font:inherit;margin-top:6px}
.bar{position:sticky;top:0;background:var(--bg);padding:8px 0;display:flex;gap:12px;align-items:center;border-bottom:1px solid var(--line);z-index:1}
button{font:inherit;padding:4px 12px;border-radius:6px;border:1px solid var(--line);background:var(--panel);color:var(--fg);cursor:pointer}
</style></head><body><div class="wrap">
<h1>__TITLE__：agent 审阅建议验收</h1>
<p class="sub">逐条看建议和它引用的源码，选“同意”或“不同意”。拿不准的可以写备注。完成后点“导出验收结果”，把 JSON 发给组织者。</p>
<div class="bar"><button onclick="exp()">导出验收结果</button><span id="cnt"></span><button onclick="allOk()">剩余未选的全部同意</button></div>
<div id="list"></div>
<h2>agent 的备注（仅供参考，不需要验收）</h2><div id="notes"></div>
</div>
<script>
const S=__SUGG__, NOTES=__NOTES__, KEY='accept-v1:__TITLE__';
let st={};try{st=JSON.parse(localStorage.getItem(KEY))||{}}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){};cnt()}
function cnt(){document.getElementById('cnt').textContent=Object.values(st).filter(v=>v.d).length+' / '+S.length+' 已选'}
function esc(s){return String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function render(){const L=document.getElementById('list');L.innerHTML='';S.forEach(s=>{const v=st[s.key]||{};const d=document.createElement('div');
 d.className='it'+(v.d==='ok'?' ok':v.d==='no'?' no':'');
 d.innerHTML='<div class="kind">'+esc(s.kind)+' · '+esc(s.key)+'</div><div class="what">'+esc(s.what)+'</div><div class="why">理由：'+esc(s.why)+'</div>'
 +s.items.map(t=>'<div class="item">'+esc(t)+'</div>').join('')+s.src.map(t=>'<pre>'+esc(t)+'</pre>').join('')
 +(s.prev?'<div class="prev">'+esc(s.prev)+'</div>':'')
 +'<div class="ch"><label><input type="radio" name="'+s.key+'" value="ok" '+(v.d==='ok'?'checked':'')+'> 同意</label><label><input type="radio" name="'+s.key+'" value="no" '+(v.d==='no'?'checked':'')+'> 不同意</label></div>'
 +'<textarea placeholder="备注（可选）">'+esc(v.n||'')+'</textarea>';
 d.querySelectorAll('input').forEach(i=>i.onchange=()=>{st[s.key]={...(st[s.key]||{}),d:i.value};save();render()});
 d.querySelector('textarea').onchange=e=>{st[s.key]={...(st[s.key]||{}),n:e.target.value};save()};
 L.appendChild(d)});cnt()}
function allOk(){S.forEach(s=>{if(!(st[s.key]||{}).d)st[s.key]={...(st[s.key]||{}),d:'ok'}});save();render()}
document.getElementById('notes').innerHTML=NOTES.length?NOTES.map(n=>'<div class="it">'+esc(n)+'</div>').join(''):'<p class="sub">无</p>';
function exp(){const b=new Blob([JSON.stringify({package:'__TITLE__',decisions:st},null,1)],{type:'application/json'});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='accept-__TITLE__.json';a.click()}
render();
</script></body></html>"""


def excerpt(files, refs):
    out = []
    for ref in refs or []:
        m = SPAN.match(ref) if isinstance(ref, str) else None
        if not m or m[1] not in files:
            continue
        lines = files[m[1]]
        a, b = int(m[2]), int(m[3] or m[2])
        b = min(b, a + 14, len(lines))
        out.append(
            f"{m[1]}:{a}-{b}\n"
            + "\n".join(f"{n:>4}| {lines[n - 1]}" for n in range(a, b + 1))
        )
    return out


def describe(table, ident):
    for a in table["actions"]:
        if a["id"] == ident:
            gov = "、".join(g["declaration"] for g in a.get("governance", [])) or "无"
            return (
                f"{ident} 动作：{a['action']}（对象：{a['counterpart']}；执行者：{a['performer']}；受约束于：{gov}）",
                a.get("evidence", []),
            )
    for d in table["declarations"]:
        if d["id"] == ident:
            return (
                f"{ident} 规定：{d['statement']}（{d['effect']}；条件：{d.get('conditions') or '无'}）",
                d.get("evidence", []),
            )
    return f"{ident}（草稿中找不到）", []


def main():
    package, table, review = (
        Path(sys.argv[1]),
        json.load(open(sys.argv[2])),
        json.load(open(sys.argv[3])),
    )
    out = Path(sys.argv[4])
    skim = json.load(open(sys.argv[5])) if len(sys.argv) > 5 else None
    files = source_files(package)
    done = set(skim["delete"]) if skim else set()
    sugg = []
    for i, x in enumerate(review.get("delete", [])):
        text, ev = describe(table, x["id"])
        prev = (
            "你在速览时已删除这一条"
            if x["id"] in done
            else ("你在速览时保留了这一条" if skim else "")
        )
        sugg.append(
            {
                "key": f"delete-{i}",
                "kind": "删除",
                "what": f"删除 {x['id']}",
                "why": x.get("reason", ""),
                "items": [text],
                "src": excerpt(files, ev),
                "prev": prev,
            }
        )
    for i, x in enumerate(review.get("merge", [])):
        t1, e1 = describe(table, x["delete"])
        t2, e2 = describe(table, x["keep"])
        gone = [i for i in (x["delete"], x["keep"]) if i in done]
        sugg.append(
            {
                "key": f"merge-{i}",
                "kind": "合并重复",
                "what": f"删除 {x['delete']}，保留 {x['keep']}（原有约束关系转到保留的那条）",
                "why": x.get("reason", ""),
                "items": [t1, t2],
                "src": excerpt(files, e1 + e2),
                "prev": f"注意：{'、'.join(gone)} 已在你速览时删除" if gone else "",
            }
        )
    for i, x in enumerate(review.get("add", [])):
        sugg.append(
            {
                "key": f"add-{i}",
                "kind": "补充" + ("动作" if x.get("kind") == "action" else "规定"),
                "what": x.get("text", ""),
                "why": x.get("reason", ""),
                "items": [],
                "src": excerpt(files, x.get("evidence")),
                "prev": "",
            }
        )
    for i, x in enumerate(review.get("fix", [])):
        text, ev = describe(table, x["id"])
        mode = "（作为另一种可接受答案）" if x.get("alternatives") else "（改为）"
        mentioned = sorted(
            i for i in done if re.search(rf"\b{i}\b", x.get("suggest", "") + x["id"])
        )
        prev = f"注意：{'、'.join(mentioned)} 已在你速览时删除" if mentioned else ""
        sugg.append(
            {
                "key": f"fix-{i}",
                "kind": "修正属性",
                "what": f"{x['id']} 的 {x.get('field')} {mode}{x.get('suggest')}",
                "why": x.get("reason", ""),
                "items": [text],
                "src": excerpt(files, (x.get("evidence") or []) + ev)[:2],
                "prev": prev,
            }
        )
    title = review.get("package", out.parent.name)
    page = (
        PAGE.replace("__TITLE__", html.escape(title))
        .replace("__SUGG__", json.dumps(sugg, ensure_ascii=False).replace("</", "<\\/"))
        .replace(
            "__NOTES__",
            json.dumps(review.get("notes", []), ensure_ascii=False).replace(
                "</", "<\\/"
            ),
        )
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(title, len(sugg))


if __name__ == "__main__":
    main()
