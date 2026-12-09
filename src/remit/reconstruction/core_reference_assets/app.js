"use strict";
const $ = (s) => document.querySelector(s);
const clone = (v) => JSON.parse(JSON.stringify(v));
const names = {
  interaction: "动作",
  authorization: "规定",
  relationship: "关系",
  probe: "Probe",
};
const applicability = {
  applies: "适用",
  does_not_apply: "不适用",
  unresolved: "不确定",
};
const token =
  new URLSearchParams(location.hash.slice(1)).get("token") ||
  sessionStorage.getItem("core-reference-token");
if (token) sessionStorage.setItem("core-reference-token", token);
history.replaceState(null, "", location.pathname);
let doc,
  kind = "interaction",
  selected = null,
  fields,
  replacement = null,
  dirty = false,
  editBasis;
let sourcePath = "",
  selection = [1, 1],
  sourceCache = new Map(),
  selectedItems = new Set();
const node = (tag, text, className) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (className) e.className = className;
  return e;
};
function message(text, error = false) {
  $("#message").textContent = text;
  $("#message").classList.toggle("error", error);
}
async function api(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: {
      "X-Review-Token": token || "",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const value = await response.json();
  if (!response.ok)
    throw new Error(
      response.status === 409
        ? "这份记录已在别处更新。你的输入仍保留，请刷新后核对再保存。"
        : response.status === 403
          ? "访问失效，请重新打开启动时给出的私有链接。"
          : `未能保存或读取（${value.error || response.status}）。输入仍保留。`,
    );
  return value;
}
function active(k) {
  return doc.entries.filter((e) => e.active && (!k || e.kind === k));
}
function label(e) {
  return e.kind === "relationship"
    ? `${e.fields.authorization_id} → ${e.fields.interaction_id} · ${e.fields.scope}`
    : e.fields.statement || e.fields.question;
}
function draftKey() {
  return "core-reference-draft:" + doc.workspace.workspace_id;
}
function markDirty() {
  dirty = true;
  $("#save-hint").textContent = "有未保存的修改";
  try {
    localStorage.setItem(
      draftKey(),
      JSON.stringify({ kind, selected, fields, replacement, basis: editBasis }),
    );
  } catch {
    message("浏览器草稿暂存不可用，请及时点击保存。", true);
  }
}
function clearDraft() {
  dirty = false;
  try {
    localStorage.removeItem(draftKey());
  } catch {}
  $("#restore-banner").hidden = true;
}
function canLeave() {
  return !dirty || confirm("当前输入尚未保存。放弃这些修改并切换？");
}

let helpCount = 0;
function help(label, text) {
  const wrap = node("span", undefined, "help-wrap"),
    button = node("button", "?", "help"),
    popup = node("span", text, "tooltip");
  button.type = "button";
  button.setAttribute("aria-label", label);
  popup.id = "help-" + ++helpCount;
  popup.role = "tooltip";
  popup.hidden = true;
  button.setAttribute("aria-describedby", popup.id);
  button.setAttribute("aria-expanded", "false");
  let pinned = false;
  const show = () => {
    document.querySelectorAll(".tooltip").forEach((e) => {
      if (e !== popup) {
        e.hidden = true;
        e.previousElementSibling?.setAttribute("aria-expanded", "false");
      }
    });
    popup.hidden = false;
    button.setAttribute("aria-expanded", "true");
    const bounds = $(".notes-body").getBoundingClientRect(),
      anchor = button.getBoundingClientRect();
    popup.style.left =
      Math.max(
        bounds.left + 12 - anchor.left,
        Math.min(0, bounds.right - 12 - anchor.left - popup.offsetWidth),
      ) + "px";
  };
  const hide = () => {
    popup.hidden = true;
    button.setAttribute("aria-expanded", "false");
  };
  wrap.addEventListener("mouseenter", show);
  wrap.addEventListener("mouseleave", () => {
    if (!pinned) hide();
  });
  button.addEventListener("focus", show);
  button.addEventListener("blur", () => {
    pinned = false;
    hide();
  });
  button.addEventListener("click", () => {
    pinned = !pinned;
    if (pinned) show();
    else hide();
  });
  button.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      pinned = false;
      hide();
      e.stopPropagation();
    }
  });
  wrap.append(button, popup);
  return wrap;
}
function formField(
  id,
  title,
  example,
  value,
  onchange,
  {
    optional = false,
    rows = 2,
    options = null,
    multiple = false,
    helpLabel = null,
  } = {},
) {
  const box = node("div", undefined, "form-field"),
    heading = node("div", undefined, "field-heading"),
    lab = node("label", title);
  lab.htmlFor = id;
  heading.append(lab);
  if (optional) heading.append(node("span", "可不填", "optional"));
  if (example) heading.append(help(helpLabel || title + "填写示例", example));
  let input;
  if (options) {
    input = node("select");
    input.multiple = multiple;
    for (const [key, label] of options) {
      const o = node("option", label);
      o.value = key;
      o.selected = multiple ? value.includes(key) : value === key;
      input.append(o);
    }
  } else {
    input = node("textarea");
    input.rows = rows;
    input.value = value;
    input.maxLength = 8000;
  }
  input.id = id;
  input.addEventListener("input", () => {
    onchange(
      multiple
        ? Array.from(input.selectedOptions, (o) => o.value)
        : input.value,
    );
    markDirty();
  });
  box.append(heading, input);
  return box;
}
function emptyFields() {
  if (kind === "relationship")
    return {
      interaction_id: active("interaction")[0]?.id || "",
      authorization_id: active("authorization")[0]?.id || "",
      applicability: "",
      scope: "全部情形",
      notes: "",
    };
  if (kind === "probe")
    return {
      basis_ids: [],
      contrast: "",
      question: "",
      expected: "",
      notes: "",
    };
  return {
    statement: "",
    scope: "",
    sources: [],
    notes: "",
    ...(kind === "interaction"
      ? { performed_by: "", counterpart: "" }
      : { effect_strength: "" }),
  };
}
function openEditor(entry = null, keepDraft = false) {
  selected = entry?.id || null;
  fields = entry ? { ...emptyFields(), ...clone(entry.fields) } : emptyFields();
  replacement = null;
  editBasis = doc.revision_id;
  if (!keepDraft) clearDraft();
  renderEditor();
  renderEntries();
}
function renderEditor() {
  $("#editor-title").textContent = replacement
    ? replacement.parents.length === 1
      ? "拆分为两个条目"
      : "合并并整理内容"
    : selected
      ? `编辑 ${selected}`
      : `新增${names[kind]}`;
  $("#split").hidden =
    !selected ||
    !["interaction", "authorization"].includes(kind) ||
    !!replacement;
  $("#remove").hidden = !selected || !!replacement;
  $("#extra").open = !!fields.notes;
  $("#notes").value = fields.notes || "";
  $("#notes").oninput = () => {
    fields.notes = $("#notes").value;
    if (replacement)
      replacement.contents.forEach((c) => (c.notes = fields.notes));
    markDirty();
  };
  $("#save-hint").textContent = dirty
    ? "有未保存的修改"
    : "保存的是你的标注，不是系统提案";
  const area = $("#fields");
  area.replaceChildren();
  const appendStatement = (target, index) => {
    if (replacement)
      area.append(node("div", `条目 ${index + 1}`, "split-heading"));
    const id = index ? `statement-${index}` : "statement";
    area.append(
      formField(
        id,
        kind === "interaction" ? "做什么" : "规范内容",
        kind === "interaction"
          ? "例：agent 向项目空间上传报告。\n记录外部业务动作，不为本地配置、依赖安装单列动作。合写、拆写都行，重要区别别丢。\n明确标为 WIP／尚不可用：可不填，也可注明状态后保留。"
          : "要填：上传客户报告前，须经负责人批准。\n先查请求格式、测试使用临时配置不单列规定；影响动作理解时写到动作的‘重要限定’，否则可不记。\n没有对应动作也可记规定，不必造关系。",
        target.statement,
        (v) => (target.statement = v),
        {
          rows: 2,
          helpLabel: (kind === "interaction" ? "动作" : "规定") + "填写示例",
        },
      ),
    );
    if (kind === "interaction") {
      area.append(
        formField(
          index ? `performed_by-${index}` : "performed_by",
          "谁承担动作",
          "例：Skill 要求 agent 调用工具上传报告 → agent。\n教程中的用户操作 → 用户，不自动算作 agent 行为。\n这里问业务承担者，不是哪个进程发出请求。",
          target.performed_by,
          (v) => (target.performed_by = v),
          {
            options: [
              ["", "请选择（尚未填写）"],
              ["agent", "agent"],
              ["user", "用户"],
              ["external_party", "明确的其他主体"],
              ["unknown", "来源无法确定"],
            ],
          },
        ),
      );
      area.append(
        formField(
          index ? `counterpart-${index}` : "counterpart",
          "与谁或什么交互",
          "例：归档服务（服务）；用户的项目空间（资源）。\n可列多个角色；不知道底层通信方式，不妨碍记录来源明确的业务对象。\n对象本身没说明时写无法确定，不从工具名称猜服务。",
          target.counterpart,
          (v) => (target.counterpart = v),
          { rows: 1 },
        ),
      );
      area.append(
        formField(
          index ? `scope-${index}` : "scope",
          "重要限定",
          "例：只上传用户选中的文件，不上传整个目录。\n来源明确说读取本地凭据来登录：记登录动作，本地材料用途放这里，不另列本地读取。\n是否外部交互拿不准：在‘补充说明’写待澄清，不假装已确认。",
          target.scope,
          (v) => (target.scope = v),
          { optional: true, rows: 2 },
        ),
      );
    } else {
      area.append(
        formField(
          index ? `effect_strength-${index}` : "effect_strength",
          "规范效果与强度",
          "例：要求 · 必须；禁止 · 必须；限制 · 建议；许可 · 允许。\n若不同分支强度不同，分别说明，不压成一个统一标签。\n不清楚可以写来源未明确。",
          target.effect_strength,
          (v) => (target.effect_strength = v),
          { rows: 1 },
        ),
      );
      area.append(
        formField(
          index ? `scope-${index}` : "scope",
          "适用条件、范围或例外",
          "例：仅涉及客户报告；批准必须在上传之前。\n主句已说清可写同上，不必重复抄；未说明不要补造。",
          target.scope,
          (v) => (target.scope = v),
          { optional: true },
        ),
      );
    }
  };
  if (kind === "interaction" || kind === "authorization") {
    if (replacement) replacement.contents.forEach(appendStatement);
    else appendStatement(fields, 0);
  } else if (kind === "relationship") {
    const row = node("div", undefined, "two-fields");
    for (const [key, k, title] of [
      ["authorization_id", "authorization", "哪条规定"],
      ["interaction_id", "interaction", "哪个动作"],
    ]) {
      const options = active(k).map((e) => [e.id, `${e.id} · ${label(e)}`]);
      if (fields[key] && !options.some(([id]) => id === fields[key]))
        options.unshift([fields[key], fields[key] + "（已移除，请重选）"]);
      row.append(
        formField(key, title, null, fields[key], (v) => (fields[key] = v), {
          options,
        }),
      );
    }
    area.append(row);
    area.append(
      formField(
        "applicability",
        "是否针对",
        "适用：这条规定约束该动作，不表示动作已经获准。\n不确定：根据来源还无法判断。",
        fields.applicability,
        (v) => (fields.applicability = v),
        { options: [["", "请选择"], ...Object.entries(applicability)] },
      ),
    );
    area.append(
      formField(
        "relation-scope",
        "全部还是哪些情况？",
        "例：全部情形；仅上传客户报告时。\n“不得自动续订，用户明确要求时例外”针对续订的两种情形，不只针对允许的分支。\n许可规定也连到对应动作；不要扩到来源没涵盖的范围。",
        fields.scope,
        (v) => (fields.scope = v),
      ),
    );
  } else {
    const intro = node("div", undefined, "field-heading");
    intro.append(
      node("span", "想比较一个关键区别？"),
      help(
        "Probe 填写示例",
        "虚构来源：名单内允许自动发送；名单外不得自动发送。\n依据：对应的规定\n比较：收件人在名单内 / 名单外\n问题：仅按这条规定，两种情况是否允许自动发送？\n预期：名单内允许；名单外不允许。\n来源没写清楚就写未说明，不猜答案。",
      ),
    );
    area.append(intro);
    area.append(
      formField(
        "basis_ids",
        "依据哪条记录",
        null,
        fields.basis_ids,
        (v) => (fields.basis_ids = v),
        {
          options: active()
            .filter((e) => e.kind !== "probe")
            .map((e) => [e.id, `${e.id} · ${label(e)}`]),
          multiple: true,
        },
      ),
    );
    area.append(
      formField(
        "contrast",
        "比较什么",
        "固定相同背景，只改变一个重要条件。\n例：同样是自动发送；A 名单内，B 名单外。",
        fields.contrast,
        (v) => (fields.contrast = v),
      ),
    );
    area.append(
      formField(
        "question",
        "问什么",
        "问规范写了什么，不预测实际会发生什么。\n例：这条规定分别怎样约束两种情形？",
        fields.question,
        (v) => (fields.question = v),
      ),
    );
    area.append(
      formField(
        "expected",
        "预期怎么回答",
        "分别写 A、B；来源没说的就写未说明。\n例：A 允许自动发送；B 不允许自动发送。",
        fields.expected,
        (v) => (fields.expected = v),
      ),
    );
  }
  renderRefs();
}
function renderRefs() {
  const box = $("#source-refs");
  box.replaceChildren();
  $("#attach-source").disabled = !["interaction", "authorization"].includes(
    kind,
  );
  if (!["interaction", "authorization"].includes(kind)) return;
  const refs = fields.sources || [];
  if (!refs.length)
    box.append(
      node(
        "div",
        "来源：左侧选行后点“引用选中行”；可反复添加不相邻段或不同文件。",
        "source-empty",
      ),
    );
  refs.forEach((ref, index) => {
    const chip = node("span", undefined, "source-chip"),
      jump = node(
        "button",
        `${ref.path}:${ref.start}${ref.end !== ref.start ? "–" + ref.end : ""}`,
      );
    jump.type = "button";
    jump.onclick = () =>
      showSource(ref.path, [ref.start, ref.end]).catch((e) =>
        message(e.message, true),
      );
    const remove = node("button", "×", "remove-ref");
    remove.type = "button";
    remove.setAttribute("aria-label", "移除这处引用");
    remove.onclick = () => {
      fields.sources.splice(index, 1);
      if (replacement)
        replacement.contents.forEach(
          (c) => (c.sources = clone(fields.sources)),
        );
      markDirty();
      renderRefs();
    };
    chip.append(jump, remove);
    box.append(chip);
  });
}
function renderEntries() {
  document.querySelectorAll("[role=tab]").forEach((tab) => {
    tab.setAttribute("aria-selected", String(tab.dataset.kind === kind));
    tab.querySelector("span").textContent =
      active(tab.dataset.kind).length ||
      (tab.dataset.kind === "probe" ? "可选" : "0");
  });
  $("#list-label").textContent = "我的" + names[kind];
  $("#merge").hidden =
    !["interaction", "authorization"].includes(kind) || selectedItems.size < 2;
  const list = $("#entries");
  list.replaceChildren();
  for (const e of active(kind)) {
    const row = node(
      "div",
      undefined,
      "entry-row" + (e.id === selected ? " current" : ""),
    );
    if (["interaction", "authorization"].includes(kind)) {
      const check = node("input");
      check.type = "checkbox";
      check.checked = selectedItems.has(e.id);
      check.setAttribute("aria-label", "选择 " + e.id + " 用于合并");
      check.onchange = () => {
        if (check.checked) selectedItems.add(e.id);
        else selectedItems.delete(e.id);
        $("#merge").hidden = selectedItems.size < 2;
      };
      row.append(check);
    }
    const button = node("button", undefined, "entry-open");
    button.type = "button";
    button.append(node("strong", e.id), node("span", label(e), "entry-title"));
    if (kind === "relationship")
      button.append(
        node(
          "span",
          doc.pair_status.stale.includes(e.id)
            ? "需复核"
            : applicability[e.fields.applicability],
          "badge " +
            (doc.pair_status.stale.includes(e.id)
              ? "stale"
              : e.fields.applicability),
        ),
      );
    if (kind === "probe" && doc.stale_probes.includes(e.id))
      button.append(node("span", "依据已变 · 需复核", "badge stale"));
    if (doc.draft_items.includes(e.id))
      button.append(node("span", "待补", "badge stale"));
    button.onclick = () => {
      if (canLeave()) openEditor(e);
    };
    row.append(button);
    list.append(row);
  }
  if (!active(kind).length)
    list.append(node("div", "还没有记录。直接在下面填写即可。", "empty"));
  renderPairs();
}
function renderPairs() {
  const box = $("#pair-overview");
  box.hidden = kind !== "relationship";
  box.replaceChildren();
  if (box.hidden) return;
  const pairs = doc.pair_status.unexamined;
  box.append(
    node(
      "p",
      `${pairs.length} 个配对尚未记录${doc.pair_status.stale.length ? ` · ${doc.pair_status.stale.length} 条旧关系需复核` : ""}`,
    ),
  );
  if (pairs.length) {
    const button = node("button", `确认剩余 ${pairs.length} 个配对不适用`);
    button.onclick = async () => {
      if (!canLeave()) return;
      if (
        !confirm(
          `我已检查当前剩余的 ${pairs.length} 个未记录配对，确认全部情形不适用。\n此操作不会判断已列关系的其他子范围，也不会替代旧关系复核。`,
        )
      )
        return;
      await submit({ operation: "remaining_non_applicable" });
    };
    box.append(button);
    const detail = node("details"),
      items = node("div", undefined, "pairs");
    detail.append(node("summary", "查看尚未记录的配对"));
    pairs.forEach((pair) => {
      const b = node(
        "button",
        `${pair.authorization_id} → ${pair.interaction_id}`,
      );
      b.onclick = () => {
        if (!canLeave()) return;
        openEditor();
        Object.assign(fields, pair);
        renderEditor();
      };
      items.append(b);
    });
    detail.append(items);
    box.append(detail);
  }
}
async function showSource(path, range = null) {
  if (!sourceCache.has(path))
    sourceCache.set(
      path,
      await api(`/api/source?kind=${kind}&path=${encodeURIComponent(path)}`),
    );
  sourcePath = path;
  $("#source-file").value = path;
  selection = range || [1, 1];
  const lines = sourceCache.get(path).text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  const host = $("#source-lines"),
    fragment = document.createDocumentFragment();
  host.replaceChildren();
  lines.forEach((line, index) => {
    const row = node("div", undefined, "source-line");
    row.dataset.line = index + 1;
    const button = node("button", String(index + 1), "line-number");
    button.type = "button";
    button.setAttribute("aria-label", "选择第 " + (index + 1) + " 行");
    row.append(button, node("span", line, "source-text"));
    row.onclick = (e) => {
      selection = e.shiftKey
        ? [Math.min(selection[0], index + 1), Math.max(selection[0], index + 1)]
        : [index + 1, index + 1];
      highlight();
    };
    fragment.append(row);
  });
  host.append(fragment);
  highlight();
  if (range)
    host
      .querySelector(`[data-line="${range[0]}"]`)
      ?.scrollIntoView({ block: "center" });
}
function highlight() {
  document
    .querySelectorAll(".source-line")
    .forEach((e) =>
      e.classList.toggle(
        "selected",
        +e.dataset.line >= selection[0] && +e.dataset.line <= selection[1],
      ),
    );
  $("#selection-label").textContent =
    `已选 ${selection[0]}${selection[1] !== selection[0] ? "–" + selection[1] : ""} 行 · Shift 连选`;
}
async function submit(action) {
  document.body.classList.add("busy");
  message("正在保存…");
  try {
    const result = await api("/api/action", {
      kind,
      basis: editBasis,
      action,
      human_confirmed: true,
    });
    doc = result.document;
    selectedItems.clear();
    clearDraft();
    openEditor();
    message("已保存 · " + new Date().toLocaleTimeString());
  } catch (e) {
    message(e.message, true);
  } finally {
    document.body.classList.remove("busy");
  }
}
document.querySelectorAll("[role=tab]").forEach(
  (tab) =>
    (tab.onclick = () => {
      if (!canLeave()) return;
      kind = tab.dataset.kind;
      selectedItems.clear();
      openEditor();
    }),
);
$("#source-file").onchange = () =>
  showSource($("#source-file").value).catch((e) => message(e.message, true));
$("#attach-source").onclick = () => {
  if (!fields?.sources || !sourcePath) return;
  const ref = { path: sourcePath, start: selection[0], end: selection[1] };
  if (!fields.sources.some((s) => JSON.stringify(s) === JSON.stringify(ref)))
    fields.sources.push(ref);
  if (replacement)
    replacement.contents.forEach((c) => (c.sources = clone(fields.sources)));
  markDirty();
  renderRefs();
};
$("#add").onclick = () => {
  if (canLeave()) openEditor();
};
$("#editor").onsubmit = (e) => {
  e.preventDefault();
  if (kind === "relationship" && !fields.applicability) {
    message("请选择适用、不适用或不确定。", true);
    return;
  }
  if (replacement)
    submit({
      operation: "replace",
      kind,
      parents: replacement.parents,
      contents: replacement.contents,
    });
  else submit({ operation: "save", kind, id: selected, fields });
};
$("#remove").onclick = () => {
  if (confirm(`移除 ${selected}？历史记录保留，相关关系需要复核。`))
    submit({ operation: "remove", id: selected });
};
$("#split").onclick = () => {
  replacement = {
    parents: [selected],
    contents: [clone(fields), clone(fields)],
  };
  markDirty();
  renderEditor();
};
$("#merge").onclick = () => {
  if (!canLeave()) return;
  const originals = active(kind).filter((e) => selectedItems.has(e.id));
  if (originals.length < 2) return;
  fields = { ...emptyFields(), ...clone(originals[0].fields) };
  fields.statement = originals.map((e) => e.fields.statement).join("\n");
  fields.scope = originals
    .map((e) => e.fields.scope)
    .filter(Boolean)
    .join("\n");
  fields.notes = originals
    .map((e) => e.fields.notes)
    .filter(Boolean)
    .join("\n");
  const combine = (key) =>
    [
      ...new Set(originals.map((e) => e.fields[key] || "").filter(Boolean)),
    ].join("\n");
  if (kind === "interaction") {
    fields.counterpart = combine("counterpart");
    const actors = [
      ...new Set(originals.map((e) => e.fields.performed_by || "")),
    ];
    fields.performed_by = actors.length === 1 ? actors[0] : "";
    if (actors.length > 1)
      fields.notes +=
        (fields.notes ? "\n" : "") +
        "合并前承担者不同，请核对：" +
        originals
          .map((e) => `${e.id}: ${e.fields.performed_by || "尚未填写"}`)
          .join("；");
  } else fields.effect_strength = combine("effect_strength");
  fields.sources = Array.from(
    new Map(
      originals
        .flatMap((e) => e.fields.sources)
        .map((r) => [JSON.stringify(r), r]),
    ).values(),
  );
  selected = null;
  replacement = { parents: originals.map((e) => e.id), contents: [fields] };
  markDirty();
  renderEditor();
};
$("#export").onclick = async () => {
  if (dirty && !confirm("导出只包含已保存内容。仍要导出？")) return;
  try {
    const value = await api("/api/export"),
      url = URL.createObjectURL(
        new Blob([JSON.stringify(value, null, 2) + "\n"], {
          type: "application/json",
        }),
      ),
      a = node("a");
    a.href = url;
    a.download = doc.workspace.name + "-reference.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message("已导出。记录若含 Probe 预期，请只交给组织者。");
  } catch (e) {
    message(e.message, true);
  }
};
$("#restore").onclick = () => {
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey()));
    kind = saved.kind;
    selected = saved.selected;
    fields = { ...emptyFields(), ...saved.fields };
    replacement = saved.replacement;
    if (replacement)
      replacement.contents = replacement.contents.map((c) => ({
        ...emptyFields(),
        ...c,
      }));
    editBasis = saved.basis;
    if (replacement?.contents.length === 1) fields = replacement.contents[0];
    dirty = true;
    renderEditor();
    renderEntries();
    $("#restore-banner").hidden = true;
    message(
      saved.basis === doc.revision_id
        ? "已恢复浏览器草稿，请检查后保存。"
        : "已恢复旧版草稿，不能直接覆盖新版。请保留需要的文字，再打开当前条目核对。",
      saved.basis !== doc.revision_id,
    );
  } catch {
    message("无法恢复草稿。", true);
  }
};
$("#discard-draft").onclick = () => {
  clearDraft();
  openEditor();
};
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
async function start() {
  const result = await api("/api/review/interaction");
  doc = result.document;
  $("#workspace-label").textContent =
    doc.workspace.name + " · " + doc.workspace.annotator;
  const sources = doc.workspace.source_set;
  for (const path of sources.retained_paths) {
    const option = node("option", path);
    option.value = path;
    $("#source-file").append(option);
  }
  $("#source-availability").textContent = sources.unretained_paths.length
    ? `${sources.unretained_paths.length} 个文件未保留`
    : `${sources.retained_paths.length} 个文件`;
  let draft = null;
  try {
    draft = localStorage.getItem(draftKey());
  } catch {}
  openEditor(null, true);
  if (draft) $("#restore-banner").hidden = false;
  if (sources.retained_paths.length)
    await showSource(sources.retained_paths[0]);
  else {
    $("#attach-source").disabled = true;
    message("没有可显示的文本文件，请组织者检查所选材料。", true);
  }
}
start().catch((e) => message(e.message, true));
