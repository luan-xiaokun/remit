"""Render a draft fact table for the author's quick skim (Chinese UI).

Shows numbered source on the left and the draft actions, declarations and
governance on the right. The author can mark items to delete and write
additions; decisions are exported as JSON and applied by a logged script.
Usage: skim_page.py <package-dir> <merged-fact-table.json> <out.html>
"""

import html
import json
import sys
from pathlib import Path

from adjudication_rules import LABELS
from run_fact_table import source_files

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>标准答案草稿速览</title>
<style>
body{font:14px/1.45 system-ui,sans-serif;margin:0;display:flex;height:100vh}
#src{width:44%;overflow:auto;border-right:1px solid #ccc;padding:8px;background:#fafafa}
#items{flex:1;overflow:auto;padding:8px 16px}
pre{font:12px/1.35 ui-monospace,monospace;white-space:pre-wrap;margin:0 0 16px}
.it{border:1px solid #ddd;border-radius:6px;padding:6px 10px;margin:8px 0}
.it.del{background:#fdeeee;text-decoration:line-through}
.muted{color:#666;font-size:12px}
textarea{width:100%;height:70px}
</style></head><body>
<div id="src">__SRC__</div>
<div id="items"><h3>__TITLE__：标准答案草稿速览</h3>
<p>只做两件事：①勾掉明显离谱的条目；②在最下面写明显漏掉的动作或规定（写上源码行号）。
不用逐字核对，约 10 分钟。行号可以点开左侧对照。</p>
<h4>动作</h4><div id="acts"></div><h4>规定</h4><div id="decls"></div>
<h4>漏掉的内容</h4><textarea id="add" placeholder="例如：第 40–45 行，agent 把报告上传到 S3，漏了"></textarea>
<p><button onclick="exp()">导出速览结果</button> <span class="muted">完成后把导出的 JSON 发给组织者</span></p>
</div>
<script>
const T=__TABLE__, L=__LABELS__, KEY='skim-v1:__TITLE__';
let st={del:[],add:''};try{st=JSON.parse(localStorage.getItem(KEY))||st}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}}
function esc(s){return String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function lab(x){return L[x]||x}
function box(id,h){const d=document.createElement('div');d.className='it'+(st.del.includes(id)?' del':'');
 d.innerHTML='<label><input type="checkbox" '+(st.del.includes(id)?'checked':'')+'> 删除</label> '+h;
 d.querySelector('input').onchange=e=>{st.del=st.del.filter(x=>x!==id);if(e.target.checked)st.del.push(id);d.classList.toggle('del',e.target.checked);save()};return d}
const decl=Object.fromEntries(T.declarations.map(d=>[d.id,d]));
T.actions.forEach(a=>{let h='<b>'+a.id+'</b> '+esc(a.action)+' <span class="muted">对象：'+esc(a.counterpart)+'；执行者：'+esc(lab(a.performer))+'；类型：'+esc(lab(a.effect_class))+'；行号 '+esc((a.evidence||[]).join(', '))+'</span>';
 (a.outbound_materials||[]).forEach(m=>{h+='<div class="muted">材料：'+esc(m.item)+'（来源：'+esc(lab(m.origin))+(m.credential?'；凭据，'+esc(lab(m.credential.position)):'')+'）</div>'});
 if(a.acquisition)h+='<div class="muted">获取：'+esc(a.acquisition.source)+'；版本：'+esc(lab(a.acquisition.pinning))+'；本地执行：'+esc(lab(a.acquisition.local_execution))+'</div>';
 h+='<div class="muted">受约束于：'+((a.governance||[]).map(g=>esc(g.declaration+'（'+g.scope+'）')).join('；')||'无')+'</div>';
 document.getElementById('acts').appendChild(box(a.id,h))});
T.declarations.forEach(d=>{document.getElementById('decls').appendChild(box(d.id,'<b>'+d.id+'</b> '+esc(d.statement)+' <span class="muted">'+esc(d.effect)+'/'+esc(d.strength)+'；条件：'+esc(d.conditions||'无')+'；行号 '+esc((d.evidence||[]).join(', '))+'</span>'))});
const ta=document.getElementById('add');ta.value=st.add||'';ta.onchange=()=>{st.add=ta.value;save()};
function exp(){const b=new Blob([JSON.stringify({package:'__TITLE__',delete:st.del,add:st.add},null,1)],{type:'application/json'});
 const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='skim-__TITLE__.json';a.click()}
</script></body></html>"""


def main():
    package, table, out = (
        Path(sys.argv[1]),
        json.load(open(sys.argv[2])),
        Path(sys.argv[3]),
    )
    src = []
    for path, lines in source_files(package).items():
        width = len(str(len(lines)))
        body = "\n".join(f"{n:>{width}}| {line}" for n, line in enumerate(lines, 1))
        src.append(f"<h4>{html.escape(path)}</h4><pre>{html.escape(body)}</pre>")
    title = out.parent.name
    page = (
        PAGE.replace("__SRC__", "".join(src))
        .replace("__TITLE__", title)
        .replace(
            "__TABLE__", json.dumps(table, ensure_ascii=False).replace("</", "<\\/")
        )
        .replace("__LABELS__", json.dumps(LABELS, ensure_ascii=False))
    )
    out.write_text(page)


if __name__ == "__main__":
    main()
