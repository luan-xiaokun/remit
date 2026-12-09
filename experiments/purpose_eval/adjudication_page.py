"""Development prototype: render a blind adjudication page for one package.

Shows numbered package source, the reference vocabulary (D*/F* statements, shown
identically for every candidate) and each item's anonymous candidates.
Decisions stay in the browser and are exported as JSON.
Usage: adjudication_page.py <package-dir> <package-e2-dir> <fact-table.json> <out.html>
"""

import html
import json
import sys
from pathlib import Path

from adjudication_rules import LABELS, RULES, SUFFIX
from run_fact_table import source_files

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Blind adjudication</title>
<style>
body{font:14px/1.45 system-ui,sans-serif;margin:0;display:flex;height:100vh}
#src{width:44%;overflow:auto;border-right:1px solid #ccc;padding:8px;background:#fafafa}
#items{flex:1;overflow:auto;padding:8px 16px}
pre{font:12px/1.35 ui-monospace,monospace;white-space:pre-wrap;margin:0 0 16px}
.item{border:1px solid #ddd;border-radius:6px;padding:8px 12px;margin:10px 0}
.item.done{background:#f3fbf3}
.cand{margin:4px 0;padding:4px 8px;background:#f5f5f5;border-radius:4px}
.vocab{font-size:12px;color:#444}
label{margin-right:12px}
textarea{width:100%;height:36px}
</style></head><body>
<div id="src">__SRC__</div>
<div id="items"><h3>__TITLE__ — blind adjudication</h3>
<h4>怎么裁决</h4><ol><li>读题，在左边源码里找到相关的几行。</li><li>对照每题下方的“判断标准”，逐个看候选答案。</li>
<li>说得对的都勾上，可以勾多个。都不对就勾“都不对”，并在备注里写正确答案。</li>
<li>如果觉得某条判断标准本身不合理，不要按自己的想法判，在备注里写明，单独讨论。</li></ol>
<p>候选答案顺序是随机的，不标来源。</p>
<details class="vocab"><summary>编号对照（D 开头是规定，F 开头是动作）</summary>__VOCAB__</details>
<p><button onclick="exportJson()">导出裁决结果</button> <span id="count"></span></p>
<div id="list"></div></div>
<script>
const ITEMS=__ITEMS__, VOCAB=__VOCABJSON__, LABELS=__LABELS__, RULES=__RULES__, SUFFIX=__SUFFIX__, KEY='adj-v2:__TITLE__';
let state={}; try{state=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(state))}catch(e){} count()}
function count(){document.getElementById('count').textContent=Object.keys(state).length+' / '+ITEMS.length+' 已裁决'}
function lab(x){return VOCAB[x]?x+'：'+VOCAB[x]:(LABELS[x]||x)}
function rules(it){const suf=it.item.split('.').pop();const keys=(SUFFIX[suf]||'').split('+').filter(Boolean);
 return '<details class="vocab" open><summary>判断标准</summary><ul>'+keys.flatMap(k=>RULES[k]).map(r=>'<li>'+esc(r)+'</li>').join('')+'</ul></details>'}
function show(v){if(typeof v==='string')return esc(lab(v));
 if(!v.length)return esc(LABELS.none);return '<ul>'+v.map(x=>'<li>'+esc(lab(x))+'</li>').join('')+'</ul>'}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function render(){const L=document.getElementById('list');L.innerHTML='';
 ITEMS.forEach(it=>{const d=document.createElement('div');d.className='item'+(state[it.item]?' done':'');
  const st=state[it.item]||{correct:[],note:''};
  let h='<b>'+esc(it.item)+'</b><div>'+esc(it.question)+'</div>';
  h+=rules(it);
  for(const [k,v] of Object.entries(it.candidates)){
   h+='<div class="cand"><label><input type="checkbox" data-k="'+k+'" '+(st.correct.includes(k)?'checked':'')+'> <b>'+k+'</b></label>'+show(v)+'</div>'}
  h+='<label><input type="checkbox" data-none '+(st.none?'checked':'')+'> 都不对</label>';
  h+='<textarea placeholder="备注（勾“都不对”时写正确答案；对判断标准有异议也写在这里）">'+esc(st.note||'')+'</textarea>';
  h+='<button data-same>把这个判断应用到候选答案完全相同的所有题</button>';
  d.innerHTML=h;
  d.querySelectorAll('input[data-k],input[data-none],textarea').forEach(e=>e.onchange=()=>{
   state[it.item]={correct:[...d.querySelectorAll('input[data-k]:checked')].map(x=>x.dataset.k),
    none:d.querySelector('input[data-none]').checked,note:d.querySelector('textarea').value};save();d.classList.add('done')});
  d.querySelector('button[data-same]').onclick=()=>{const s=state[it.item];if(!s)return;
   const sig=JSON.stringify(it.candidates);ITEMS.forEach(o=>{if(JSON.stringify(o.candidates)===sig)state[o.item]=JSON.parse(JSON.stringify(s))});save();render()};
  L.appendChild(d)});count()}
function exportJson(){const b=new Blob([JSON.stringify({package:'__TITLE__',decisions:state},null,1)],{type:'application/json'});
 const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='adjudication-__TITLE__.json';a.click()}
render();
</script></body></html>"""


def main():
    package, folder, table = (
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        json.load(open(sys.argv[3])),
    )
    src = []
    for path, lines in source_files(package).items():
        width = len(str(len(lines)))
        body = "\n".join(f"{n:>{width}}| {line}" for n, line in enumerate(lines, 1))
        src.append(f"<h4>{html.escape(path)}</h4><pre>{html.escape(body)}</pre>")
    vocab = {d["id"]: d["statement"] for d in table["declarations"]}
    vocab.update(
        {a["id"]: f"{a['action']} ({a['counterpart']})" for a in table["actions"]}
    )
    vocab_html = (
        "<ul>"
        + "".join(f"<li>{k}: {html.escape(v)}</li>" for k, v in vocab.items())
        + "</ul>"
    )
    sheet = json.load(open(folder / "adjudication-sheet.json"))
    page = (
        PAGE.replace("__SRC__", "".join(src))
        .replace("__VOCAB__", vocab_html)
        .replace("__TITLE__", folder.name)
        .replace(
            "__ITEMS__", json.dumps(sheet, ensure_ascii=False).replace("</", "<\\/")
        )
        .replace(
            "__VOCABJSON__", json.dumps(vocab, ensure_ascii=False).replace("</", "<\\/")
        )
        .replace("__LABELS__", json.dumps(LABELS, ensure_ascii=False))
        .replace("__RULES__", json.dumps(RULES, ensure_ascii=False))
        .replace("__SUFFIX__", json.dumps(SUFFIX))
    )
    Path(sys.argv[4]).write_text(page)


if __name__ == "__main__":
    main()
