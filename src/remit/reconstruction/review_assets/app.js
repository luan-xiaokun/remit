// Source and proposal text only enter textContent/value, never HTML or executable markup.
import { relationshipOverview } from "./relationship_overview.js";
const $ = (id) => document.getElementById(id);
const clone = (value) => structuredClone(value);
const state = {
  kind: "interaction",
  page: null,
  selected: null,
  draft: null,
  checked: new Set(),
  sourceSelection: null,
  busy: false,
  mapFocus: null,
  pages: new Map(),
  selections: new Map(),
  sourceDocument: null,
  citationFocus: null,
};
const token =
  new URLSearchParams(location.hash.slice(1)).get("token") ||
  sessionStorage.getItem("review-token");
if (token) sessionStorage.setItem("review-token", token);
history.replaceState(null, "", location.pathname);

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, action, className) {
  const node = element("button", text, className);
  node.type = "button";
  node.addEventListener("click", () =>
    Promise.resolve().then(action).catch(failure),
  );
  return node;
}
function message(text, error = false) {
  $("message").textContent = text;
  $("message").className = error ? "error" : "";
}
function failure(error) {
  message(error.message || String(error), true);
}
async function api(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    cache: "no-store",
    headers: {
      "X-Review-Token": token || "",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const value = await response.json();
  if (!response.ok) {
    const hint =
      response.status === 409
        ? "页面内容已过时，请点“刷新”后再操作。"
        : response.status === 403
          ? "请用本地服务打印出的私有链接打开页面。"
          : response.status >= 500
            ? "写入结果不确定，请先刷新再重试。"
            : "";
    const plain = {
      "curation.text":
        "有一个文字字段是空的或太长（理由、restriction、rationale 或端点）",
      "relationship.references":
        "某个引用列表是空的（interaction_refs、subject_refs、basis_refs 或证据）",
      "relationship.subject_reference":
        "subject_refs 里有一项不在 interaction_refs 里",
      "relationship.pointer": "某个引用路径在端点内容里找不到",
      "relationship.duplicate_reference": "某个引用列表里有重复项",
      "relationship.duplicate_constraint": "有两条完全相同的 Scope constraint",
      "relationship.support_reference": "证据不属于这两个端点",
      "relationship.endpoint_membership": "选中的端点不是当前已接受的对象",
      "relationship.final_decision": "这条已经有决定了，请用“改为…”按钮改判",
      "relationship.closure_pair_not_open": "这一组已有决定或还有待审提议，不能收尾",
      "relationship.competing_replacement": "同一条已有另一个被接受的修改版本，请先改判其中一个",
      "relationship.decision": "决定的对象或取值不对",
      "relationship.migration": "迁移参数不对",
      "curation.decision_subject": "这条已经有决定了，请用“改为…”按钮改判",
      "curation.stale_decision_correction": "要改判的决定已经变了，请刷新后再改",
      "curation.superseded_subject": "这条已被新版本替换，请审新版本",
      "curation.shape": "提交的内容格式不对",
      "run.stale_review_packet": "页面内容已过时，请点“刷新”",
      "web.stale_view": "页面内容已过时，请点“刷新”",
      "web.batch_selection": "批量选择里有不能处理的条目（已审过或不存在）",
      "run.export_before_endpoint_review": "动作或规定还没审完",
      "run.export_incomplete_relationships": "还有对应关系没审完",
      "guided_review.field_judgment": "字段判断的内容不对",
      "guided_review.field_value": "这个字段不接受这个值",
    }[value.error];
    throw new Error(
      [plain || value.error, hint].filter(Boolean).join(" ") +
        (plain ? `（${value.error}）` : ""),
    );
  }
  return value;
}
async function busy(action) {
  if (state.busy) {
    message("正在处理上一个操作，请稍候…");
    return;
  }
  state.busy = true;
  document.body.classList.add("busy");
  $("refresh").disabled = true;
  try {
    return await action();
  } finally {
    state.busy = false;
    document.body.classList.remove("busy");
    $("refresh").disabled = false;
  }
}
function rows() {
  return state.page?.packet.view.revisions || [];
}
const DEFAULT_REASON = "审核者确认";
// A draft stays valid while every revision it was made from is still on the page.
function draftParentsPresent(draft) {
  const ids = new Set(rows().map((r) => r.revision_id));
  return (draft.parents || []).every((p) => ids.has(p));
}
// One supporting record per endpoint, source spans first (as declaration closure does).
function bestSupport(content, allowed) {
  const { interactions, authorizations } = relationshipEndpoints();
  const pick = (e) =>
    e?.support_records
      ?.filter((r) => allowed.has(r.support_ref))
      .sort(
        (a, b) =>
          (a.kind !== "checked-source-span") - (b.kind !== "checked-source-span") ||
          (a.support_ref < b.support_ref ? -1 : 1),
      )[0]?.support_ref;
  return [
    pick(authorizations.find((e) => e.revision_ref === content.authorization_ref)),
    pick(interactions.find((e) => e.revision_ref === content.interaction_ref)),
  ].filter(Boolean);
}
const overview = relationshipOverview({
  host: $("relationship-overview"),
  element,
  button,
  label,
  status: (row) => pretty(status(row)),
  open(id) {
    $("relationship-overview").hidden = true;
    document.querySelector("main").hidden = false;
    if (id) select(id);
  },
  async close(authorization_ref, interaction_refs, reason) {
    if (state.busy) throw new Error("正在处理上一个操作，请稍候。");
    await busy(async () => {
      try {
        await api("/api/action", {
          basis: state.page.basis,
          kind: "relationship",
          action: { kind: "closure", authorization_ref, interaction_refs, reason },
          human_confirmed: true,
        });
      } finally {
        state.pages.clear();
      }
      await load("relationship");
      message(
        `已收尾 ${interaction_refs.length} 个组合，记为“不适用”。`,
      );
    });
  },
  async migrate(reason) {
    if (state.busy) throw new Error("正在处理上一个操作，请稍候。");
    await busy(async () => {
      try {
        await api("/api/action", {
          basis: state.page.basis,
          kind: "relationship",
          action: { kind: "migrate-stale", reason, accept: true },
          human_confirmed: true,
        });
      } finally {
        state.pages.clear();
      }
      await load("relationship");
      message("失效的对应关系已迁移到修改后的动作或规定上，并已接受。");
    });
  },
  async submit(subjects, decision, reason) {
    if (state.busy) throw new Error("正在处理上一个操作，请稍候。");
    await busy(async () => {
      try {
        await api("/api/action", {
          basis: state.page.basis,
          kind: "relationship",
          action: { kind: "batch-decision", subjects, decision, reason },
          human_confirmed: true,
        });
      } finally {
        state.pages.clear();
      }
      await load("relationship");
      message(
        `已记录 ${subjects.length} 条决定。`,
      );
    });
  },
});
$("show-overview").addEventListener("click", () => {
  if (state.busy) return;
  saveDraft();
  $("relationship-overview").hidden = false;
  document.querySelector("main").hidden = true;
});
function selected() {
  return rows().find((r) => r.revision_id === state.selected);
}
function label(content) {
  // Relationships are named by their endpoint pair; rationales are often alike.
  if (typeof content.applicability === "string" && content.authorization_ref) {
    const { interactions, authorizations } = relationshipEndpoints();
    const a = authorizations.find((e) => e.revision_ref === content.authorization_ref);
    const i = interactions.find((e) => e.revision_ref === content.interaction_ref);
    const id = (e) => e?.content?.local_id || e?.endpoint?.content?.local_id || "?";
    const act = (e) => {
      const op = (e?.content || e?.endpoint?.content || {}).operation || {};
      const d = op.description?.value || op.description || op.action?.value || op.action || "";
      return typeof d === "string" ? d : "";
    };
    const what = act(i);
    return `${id(a)} → ${id(i)}${what ? " · " + (what.length > 60 ? what.slice(0, 60) + "…" : what) : ""}`;
  }
  return (
    content.operation?.description?.value ||
    content.summary ||
    (typeof content.applicability === "string"
      ? content.rationale
      : content.local_id) ||
    "（无标题）"
  );
}
function scopeBadge(value) {
  const meanings = {
    applies:
      "这条规定管这个动作（在所写范围内）。",
    does_not_apply:
      "这条规定不管这个动作。",
    unresolved:
      "说不清这条规定管不管这个动作。",
  };
  const badge = element(
    "span",
    `判断：${pretty(value)}`,
    `scope-badge ${value}`,
  );
  badge.title = meanings[value];
  return badge;
}
const REVIEW_TEXT = {
  edited: "已修改 · 请对下面的新版本做决定",
  edit_pending: "修改后的版本 · 请对它做决定",
};
function reviewBadge(row) {
  const s = status(row);
  return element("span", `状态：${REVIEW_TEXT[s] || pretty(s)}`, "badge " + s);
}
function status(row) {
  const view = state.page.packet.view;
  if (state.kind === "relationship") {
    const accepted = view.accepted_relationships.find(
      (a) => a.revision.revision_id === row.revision_id,
    );
    // An edit is appended as a new revision after its parent; until the edit is
    // decided, mark the parent as edited and the edit as the one to decide.
    const editPending = (ref) =>
      rows().some(
        (r) => r.parent_revision_ref === ref && !view.decisions[r.revision_id],
      );
    if (accepted) {
      if (accepted.current_status === "stale") return "stale";
      return editPending(row.revision_id) ? "edited" : "accepted";
    }
    if (view.superseded_revision_refs.includes(row.revision_id))
      return "superseded";
    if (row.parent_revision_ref && !view.decisions[row.revision_id])
      return "edit_pending";
  } else {
    if (view.current_accepted.includes(row.revision_id)) return "accepted";
    if (view.superseded.includes(row.revision_id)) return "superseded";
  }
  const decision = view.decisions[row.revision_id]?.decision;
  return decision === "defer" ? "deferred" : decision || "pending";
}
function draftKey() {
  return [
    "remit-review",
    ...(state.page.mode === "reference-annotation"
      ? [state.page.mode, state.page.packet.basis.workspace_id]
      : []),
    state.page.packet.basis.package_id,
    state.page.packet.run_name,
    state.page.reviewer,
    state.kind,
    state.selected || "new",
  ].join(":");
}
function saveDraft() {
  if (!state.draft) return;
  state.draft.reason = $("reason").value;
  try {
    localStorage.setItem(draftKey(), JSON.stringify(state.draft));
  } catch {
    message(
      "浏览器存储不可用，离开前请保持页面打开或复制草稿。",
      true,
    );
  }
}
function restoreDraft() {
  try {
    const raw = localStorage.getItem(draftKey());
    if (!raw) return;
    state.draft = JSON.parse(raw);
    if (state.draft.basis !== state.page.basis && draftParentsPresent(state.draft))
      state.draft.basis = state.page.basis;
    if (state.draft.basis !== state.page.basis)
      message("恢复了一份草稿，但它基于的那条已不在当前页面上，请放弃后重新修改。", true);
    else message("已恢复本地草稿（还没保存）。");
  } catch {
    message("本地草稿无法恢复，没有提交任何内容。", true);
  }
}
function manifestPaths() {
  const e = state.page.packet.evidence;
  const manifests =
    state.kind === "relationship"
      ? Object.values(e.source_manifests)
      : [e.source_set];
  return [...new Set(manifests.flatMap((m) => m.retained_paths))].sort();
}
async function load(kind = state.kind, prefer = null, refresh = false) {
  const showOverview =
    kind !== state.kind || !state.page || !$("relationship-overview").hidden;
  saveDraft();
  closeSourceCitations();
  if (state.page) state.selections.set(state.kind, state.selected);
  if (refresh) state.pages.clear();
  let page = state.pages.get(kind);
  if (!page) {
    page = await api((refresh ? "/api/review/" : "/api/loaded-review/") + kind);
    page.loaded_at ||= new Date().toISOString();
    state.pages.set(kind, page);
  }
  state.kind = kind;
  state.page = page;
  if (state.suggestions === undefined)
    state.suggestions = await api("/api/suggestions").catch(() => null);
  const referenceMode = page.mode === "reference-annotation";
  document.querySelector(".mode").textContent = referenceMode
    ? "参考标注"
    : "审核";
  document.querySelector(".citation-controls").hidden = referenceMode;
  $("citation-notice").hidden = referenceMode;
  $("export-annotation").hidden = !referenceMode;
  $("annotation-notice").hidden = !referenceMode;
  if (referenceMode) {
    const manifests =
      kind === "relationship"
        ? Object.values(page.packet.evidence.source_manifests)
        : [page.packet.evidence.source_set];
    const unretained = [
      ...new Set(manifests.flatMap((m) => m.unretained_paths)),
    ];
    $("annotation-notice").textContent =
      `Source-only annotation · No system proposals or LLM suggestions. Saved revisions belong to this annotator; this is not adjudicated gold. ${unretained.length ? "Not retained for reading: " + unretained.join(", ") : "All inventoried files retained for reading; this does not establish complete annotation."}`;
  }
  state.mapFocus = null;
  $("show-map").hidden = kind !== "relationship";
  state.checked.clear();
  state.draft = null;
  document
    .querySelectorAll("[data-kind]")
    .forEach((n) => n.classList.toggle("active", n.dataset.kind === kind));
  $("run-name").textContent = page.packet.run_name;
  $("reviewer").textContent = page.reviewer;
  $("snapshot-notice").textContent =
    `页面加载于 ${new Date(page.loaded_at).toLocaleTimeString()}`;
  const totals = rows().reduce((acc, r) => {
    const key = status(r);
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  $("counts").textContent = Object.entries(totals)
    .map(([k, v]) => `${v} ${k}`)
    .join(" · ");
  $("source-file").replaceChildren(
    ...manifestPaths().map((path) => {
      const o = element("option", path);
      o.value = path;
      return o;
    }),
  );
  $("merge").hidden = $("split").hidden = kind === "relationship";
  $("apply-check").hidden = !(state.suggestions && kind === "authorization");
  // The server accepts batch decisions on outstanding relationship proposals too.
  $("select-shown-pending").hidden = $("review-selected").hidden =
    state.page.mode !== "assisted-review";
  prefer ||= state.selections.get(kind);
  state.selected = rows().some((r) => r.revision_id === prefer)
    ? prefer
    : rows().find((r) => ["pending", "edit_pending"].includes(status(r)))
        ?.revision_id ||
      rows()[0]?.revision_id ||
      null;
  restoreDraft();
  renderList();
  renderObject();
  const assistedRelationships = kind === "relationship" && !referenceMode;
  $("show-overview").hidden = !assistedRelationships;
  $("relationship-overview").hidden = !(assistedRelationships && showOverview);
  document.querySelector("main").hidden = assistedRelationships && showOverview;
  if (assistedRelationships) overview.load(page);
  if ($("relationship-map").open) renderMap();
  if ($("source-file").value) await showSource($("source-file").value);
}
function renderList() {
  const query = $("search").value.toLowerCase();
  const filter = $("filter").value;
  const shown = rows()
    .filter((r) => String(label(r.content)).toLowerCase().includes(query))
    .filter((r) => {
      const s = status(r);
      return (
        filter === "all" ||
        s === filter ||
        (filter === "pending" && ["deferred", "edit_pending"].includes(s)) ||
        (filter === "history" && ["reject", "superseded", "edited"].includes(s))
      );
    });
  $("objects").replaceChildren(
    ...shown.map((r) => {
      const row = element(
        "div",
        undefined,
        "object-row" + (state.selected === r.revision_id ? " selected" : ""),
      );
      const check = element("input");
      check.type = "checkbox";
      check.checked = state.checked.has(r.revision_id);
      check.setAttribute("aria-label", `Select: ${label(r.content)}`);
      check.addEventListener("change", () =>
        check.checked
          ? state.checked.add(r.revision_id)
          : state.checked.delete(r.revision_id),
      );
      check.hidden = state.page.mode !== "assisted-review";
      const pick = button(String(label(r.content)), () =>
        select(r.revision_id),
      );
      pick.dataset.revision = r.revision_id;
      pick.append(
        element("br"),
        ...(state.kind === "relationship"
          ? [scopeBadge(r.content.applicability)]
          : []),
        reviewBadge(r),
        ...suggestionBadges(r),
      );
      row.append(check, pick);
      return row;
    }),
  );
  if (!shown.length)
    $("objects").append(element("p", "这里没有内容。", "muted"));
  if (state.kind === "relationship") {
    const pending = state.page.packet.view.worklist.filter(
      (p) => p.status === "unexamined",
    ).length;
    if (pending)
      $("objects").append(
        element(
          "p",
          `还有 ${pending} 个组合没审过，可以在汇总视图里收尾。`,
          "muted",
        ),
      );
  }
}
function select(id) {
  saveDraft();
  state.selected = id;
  state.draft = null;
  restoreDraft();
  renderList();
  renderObject();
}
function group(title, open = false) {
  const wrapper = element("details", undefined, "group");
  wrapper.open = open;
  wrapper.append(element("summary", title));
  const body = element("div", undefined, "group-body");
  wrapper.append(body);
  return [wrapper, body];
}
const ZH = {
  pending: "待审", deferred: "暂缓", accepted: "已接受", accept: "接受",
  reject: "拒绝", defer: "暂缓", superseded: "已替换", stale: "已失效",
  edited: "已修改", edit_pending: "修改待定", applies: "适用",
  does_not_apply: "不适用", unresolved: "说不清", unexamined: "未审",
  proposed: "待审", reviewed: "已审", edit: "修改", split: "拆分",
  merge: "合并", add: "新增", current: "当前", interaction: "动作",
  authorization: "规定", relationship: "对应关系",
};
const pretty = (name) =>
  ZH[name] ||
  String(name)
    .replaceAll("_", " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());

// Presentation of the verified packet only: no inference, pairing or review writes.
function svgElement(tag, attrs = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs))
    node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
function mapButton(node, title, action) {
  node.setAttribute("role", "button");
  node.setAttribute("tabindex", "0");
  node.setAttribute("aria-label", title);
  node.append(svgElement("title", {}, title));
  node.addEventListener("click", action);
  node.addEventListener("keydown", (event) => {
    if (["Enter", " "].includes(event.key)) {
      event.preventDefault();
      action();
    }
  });
  return node;
}
function openMapRevision(row) {
  $("relationship-map").close();
  $("relationship-overview").hidden = true;
  document.querySelector("main").hidden = false;
  select(row.revision_id);
}
function renderMap() {
  if (state.kind !== "relationship") return;
  const { evidence: snapshot, view } = state.page.packet;
  const drawing = $("map-drawing");
  drawing.replaceChildren();
  const byId = new Map(rows().map((row) => [row.revision_id, row]));
  const currentIds = new Set(
    view.accepted_relationships
      .filter((r) => r.current_status === "current")
      .map((r) => r.revision.revision_id),
  );
  const pairs = view.worklist.map((pair) => ({
    ...pair,
    current: pair.revision_refs
      .filter((id) => currentIds.has(id))
      .map((id) => byId.get(id)),
    pending: pair.outstanding_revision_refs.map((id) => byId.get(id)),
  }));
  const endpoints = new Map();
  const height = Math.max(
    220,
    60 +
      Math.max(snapshot.authorizations.length, snapshot.interactions.length) *
        150,
  );
  drawing.setAttribute("viewBox", `0 0 1000 ${height}`);
  drawing.setAttribute("width", "1000");
  drawing.setAttribute("height", height);
  const focus = state.mapFocus;
  const focusedPair = focus && typeof focus === "object" ? focus.pair_id : null;
  const matches = (pair) =>
    !focus ||
    (focusedPair
      ? pair.pair_id === focusedPair
      : [pair.interaction_ref, pair.authorization_ref].includes(focus));
  const selectedEndpoints = new Set(
    pairs
      .filter(matches)
      .flatMap((p) => [p.interaction_ref, p.authorization_ref]),
  );
  if (typeof focus === "string") selectedEndpoints.add(focus);
  const focusedPaths = [];
  for (const [kind, items, x] of [
    ["authorization", snapshot.authorizations, 20],
    ["interaction", snapshot.interactions, 650],
  ]) {
    drawing.append(
      svgElement(
        "text",
        { x, y: 26, class: "map-column-title" },
        kind === "authorization"
          ? "规定"
          : "Interactions",
      ),
    );
    items.forEach((endpoint, index) =>
      endpoints.set(endpoint.revision_ref, {
        endpoint,
        kind,
        x,
        y: 48 + index * 150,
      }),
    );
  }
  for (const pair of pairs) {
    const left = endpoints.get(pair.authorization_ref),
      right = endpoints.get(pair.interaction_ref);
    const groups = [
      [
        "applies",
        pair.current.filter((r) => r.content.applicability === "applies"),
      ],
      [
        "unresolved",
        pair.current.filter((r) => r.content.applicability === "unresolved"),
      ],
      [
        "does-not-apply",
        $("map-negatives").checked
          ? pair.current.filter(
              (r) => r.content.applicability === "does_not_apply",
            )
          : [],
      ],
      ["pending", $("map-proposals").checked ? pair.pending : []],
    ].filter(([, records]) => records.length);
    groups.forEach(([kind, records], index) => {
      const offset = (index - (groups.length - 1) / 2) * 13;
      const y1 = left.y + 62 + offset,
        y2 = right.y + 62 + offset;
      const isSelected =
        !!focus && matches(pair) && (!focusedPair || focus.category === kind);
      const d = `M 350 ${y1} C 470 ${y1}, 530 ${y2}, 650 ${y2}`;
      const path = svgElement("path", {
        d,
        class: `map-edge ${kind}${isSelected ? " selected" : focus ? " dim" : ""}`,
        "aria-pressed": String(isSelected),
      });
      const title = `${kind === "pending" ? "Pending proposal" : "Reviewed " + kind.replaceAll("-", " ")} · ${records.length} scoped revision(s) · ${label(left.endpoint.content)} → ${label(right.endpoint.content)}`;
      mapButton(path, title, () => {
        state.mapFocus = { pair_id: pair.pair_id, category: kind };
        renderMap();
      });
      if (isSelected)
        focusedPaths.push(
          svgElement("path", { d, class: "map-selection-halo" }),
          path,
        );
      else drawing.append(path);
    });
  }
  drawing.append(...focusedPaths);
  for (const [ref, { endpoint, kind, x, y }] of endpoints) {
    const related = pairs.filter((p) => p[kind + "_ref"] === ref);
    const count = (applicability) =>
      related
        .flatMap((p) => p.current)
        .filter((r) => r.content.applicability === applicability).length;
    const connected = related.filter((p) =>
      p.current.some((r) => r.content.applicability !== "does_not_apply"),
    ).length;
    const title = String(label(endpoint.content));
    const node = svgElement("g", {
      class: `map-node${focus ? (selectedEndpoints.has(ref) ? " selected" : " dim") : ""}`,
      "aria-pressed": String(!!focus && selectedEndpoints.has(ref)),
      "data-endpoint-kind": kind,
    });
    drawing.append(node);
    node.append(svgElement("rect", { x, y, width: 330, height: 126, rx: 8 }));
    const summary = `${connected} linked endpoint(s) · ${count("applies")} applies · ${count("unresolved")} unresolved`;
    // Split display text only. Full semantics remain in the endpoint/revision panels.
    let remaining = Array.from(title);
    for (let index = 0; index < 2 && remaining.length; index++) {
      const text = svgElement("text", {
        x: x + 12,
        y: y + 23 + index * 18,
        class: "map-node-title",
      });
      node.append(text);
      let line = "";
      while (remaining.length) {
        text.textContent =
          line +
          remaining[0] +
          (index === 1 && remaining.length > 1 ? "…" : "");
        if (text.getComputedTextLength() > 304) break;
        line += remaining.shift();
      }
      text.textContent = line + (index === 1 && remaining.length ? "…" : "");
    }
    node.append(
      svgElement(
        "text",
        { x: x + 12, y: y + 69, class: "map-node-count" },
        summary,
      ),
    );
    node.append(
      svgElement(
        "text",
        { x: x + 12, y: y + 89, class: "map-node-count" },
        `${count("does_not_apply")} non-applicable · ${related.reduce((n, p) => n + p.pending.length, 0)} pending`,
      ),
    );
    node.append(
      svgElement(
        "text",
        { x: x + 12, y: y + 109, class: "map-node-count" },
        `${related.filter((p) => p.status === "unexamined").length} unexamined pair(s) · revision …${ref.slice(-8)}`,
      ),
    );
    drawing.append(
      mapButton(node, title + " · " + summary, () => {
        state.mapFocus = ref;
        renderMap();
      }),
    );
  }
  $("map-summary").textContent =
    `${snapshot.authorizations.length} 条规定 · ${snapshot.interactions.length} 个动作 · ${pairs.length} 个组合 · ${pairs.filter((p) => p.status === "unexamined").length} 个未审`;
  const detail = $("map-pairs");
  detail.replaceChildren(
    element(
      "h3",
      focusedPair
        ? `Selected connection · ${pretty(focus.category)}`
        : focus
          ? "Selected endpoint"
          : "All pairs",
    ),
  );
  if (focus)
    detail.append(
      element(
        "p",
        "只突出显示选中的部分，点“显示全部”恢复。",
        "muted",
      ),
    );
  const shown = pairs.filter(matches);
  if (!shown.length)
    detail.append(
      element(
        "p",
        "没有需要审的组合。",
      ),
    );
  for (const pair of shown) {
    const card = element("section", undefined, "map-pair");
    card.append(
      element(
        "h4",
        `${label(endpoints.get(pair.authorization_ref).endpoint.content)} → ${label(endpoints.get(pair.interaction_ref).endpoint.content)}`,
      ),
    );
    card.append(
      element(
        "p",
        `${pretty(pair.status)}${pair.status === "unexamined" ? " — never examined; not a negative relationship." : " — worklist status, not permission."}`,
        "muted",
      ),
    );
    for (const row of [...pair.current, ...pair.pending]) {
      const entry = element("div", undefined, "map-judgment");
      entry.append(
        button(
          `Open revision · ${currentIds.has(row.revision_id) ? "reviewed" : status(row)} · ${pretty(row.content.applicability)}`,
          () => openMapRevision(row),
        ),
      );
      entry.append(element("p", row.content.rationale));
      const [scope, body] = group("范围");
      body.append(
        element("pre", JSON.stringify(row.content.target_scope, null, 2)),
      );
      entry.append(scope);
      card.append(entry);
    }
    if (
      pair.status !== "unexamined" &&
      !pair.current.length &&
      !pair.pending.length
    )
      card.append(
        element(
          "p",
          "这一组没有已接受的判断，也没有待审提议。",
          "muted",
        ),
      );
    detail.append(card);
  }
  const history = rows().filter(
    (r) =>
      !currentIds.has(r.revision_id) &&
      !pairs.some((p) => p.pending.includes(r)),
  );
  $("map-history").replaceChildren(
    ...history.map((row) =>
      button(`${status(row)} · ${label(row.content)}`, () =>
        openMapRevision(row),
      ),
    ),
  );
  if (!history.length)
    $("map-history").append(
      element("p", "没有失效或历史版本。"),
    );
}
function dereference(schema, root) {
  if (!schema) return {};
  if (schema.$ref) return root.$defs[schema.$ref.split("/").at(-1)];
  return schema;
}
function variants(schema, root) {
  const s = dereference(schema, root);
  return s.anyOf || [s];
}
function valueType(value) {
  return value === null
    ? "null"
    : Array.isArray(value)
      ? "array"
      : typeof value === "number"
        ? "integer"
        : typeof value;
}
function defaultValue(schema, root) {
  schema = dereference(schema, root);
  if (schema.anyOf)
    return defaultValue(
      schema.anyOf.find((s) => s.type === "null") || schema.anyOf[0],
      root,
    );
  if (schema.properties?.presence && schema.properties?.resolution) {
    return Object.fromEntries(
      Object.entries(schema.properties).map(([k, s]) => [
        k,
        k === "presence"
          ? "unchecked"
          : k === "resolution"
            ? "unknown"
            : k === "value"
              ? null
              : defaultValue(s, root),
      ]),
    );
  }
  if (schema.type === "object" || schema.properties)
    return Object.fromEntries(
      Object.entries(schema.properties || {}).map(([k, s]) => [
        k,
        defaultValue(s, root),
      ]),
    );
  if (schema.type === "array") return [];
  if (schema.type === "integer" || schema.type === "number")
    return schema.minimum || 1;
  if (schema.type === "null") return null;
  if (schema.type === "boolean") return false;
  return "";
}
function changed() {
  saveDraft();
}
// Human-readable relationship choices: endpoint labels and source excerpts instead of hashes.
function relationshipEndpoints() {
  const snapshot = state.page.packet.evidence;
  return { interactions: snapshot.interactions, authorizations: snapshot.authorizations };
}
function endpointLabel(endpoint) {
  if (!endpoint) return "";
  const c = endpoint.endpoint?.content || endpoint.content || {};
  const v = (x) => (x && typeof x.value === "string" ? x.value : typeof x === "string" ? x : "");
  const parts = c.bindings
    ? [v(c.counterparts?.[0]?.entity), v(c.bindings?.[0]?.channel), v(c.bindings?.[0]?.value)]
    : [v(c.applicability?.conditions), v(c.external_relevance), v(c.decision_protocol?.[0]?.requirement_or_consequence)];
  const text = parts.filter(Boolean).join(" | ");
  return `${c.local_id || "?"} · ${text.length > 140 ? text.slice(0, 140) + "…" : text}`;
}
function sourceExcerpt(kind, path, start, end) {
  // Interaction packets carry no file text; the same files appear with text elsewhere.
  const groups = [state.page.packet.sources?.[kind], ...Object.values(state.page.packet.sources || {})];
  const src = groups
    .flatMap((g) => g?.sources || g?.case?.sources || [])
    .find((s) => s.path === path && typeof s.text === "string");
  if (!src) return "";
  const lines = src.text.split("\n").slice(start - 1, Math.min(end, start + 2));
  const text = lines.join(" ").replace(/\s+/g, " ").trim();
  return text.length > 120 ? text.slice(0, 120) + "…" : text;
}
function endpointSupportChoices(endpoint, kind) {
  if (!endpoint) return [];
  const seen = new Set();
  const result = [];
  for (const r of endpoint.support_records) {
    const rec = r.record || {};
    if (!rec.path || !rec.start_line) continue;
    const end = rec.end_line || rec.start_line;
    const key = `${rec.path}:${rec.start_line}-${end}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const tag = kind === "authorization" ? "规定" : "交互";
    const id = endpoint.content?.local_id || "";
    result.push([
      r.support_ref,
      `${tag} ${id} · ${rec.path}:${rec.start_line}${end !== rec.start_line ? "-" + end : ""} · ${sourceExcerpt(kind, rec.path, rec.start_line, end)}`,
    ]);
  }
  return result;
}
// Mirrors the server's relationship content checks (relationship/model.py) so a
// failed save names the exact field instead of a bare error code.
function checkRelationshipDraft(c, reason) {
  const problems = [];
  const blank = (v) => typeof v !== "string" || !v.trim();
  const refList = (v, label) => {
    if (!Array.isArray(v) || !v.length)
      problems.push(`${label} 不能为空列表（填 "" 表示整个对象）`);
    else if (v.length > 32) problems.push(`${label} 最多 32 项`);
    else if (new Set(v).size !== v.length) problems.push(`${label} 有重复项`);
    else if (v.some((r) => typeof r !== "string"))
      problems.push(`${label} 每一项都必须是文字`);
  };
  const { interactions, authorizations } = relationshipEndpoints();
  if (!authorizations.some((e) => e.revision_ref === c.authorization_ref))
    problems.push("端点：没有选中有效的规定（authorization_ref）");
  if (!interactions.some((e) => e.revision_ref === c.interaction_ref))
    problems.push("端点：没有选中有效的交互（interaction_ref）");
  if (!["applies", "does_not_apply", "unresolved"].includes(c.applicability))
    problems.push("applicability 必须是 applies / does_not_apply / unresolved");
  const scope = c.target_scope || {};
  refList(scope.interaction_refs, "范围 → interaction_refs");
  (scope.constraints || []).forEach((k, i) => {
    const at = `范围 → 第 ${i + 1} 条限定`;
    if (blank(k.restriction)) problems.push(`${at} → restriction 是空的`);
    else if (k.restriction.length > 2048)
      problems.push(`${at} → restriction 超过 2048 字`);
    refList(k.subject_refs, `${at} → subject_refs`);
    refList(k.basis_refs, `${at} → basis_refs`);
    const allowed = new Set(scope.interaction_refs || []);
    if (Array.isArray(k.subject_refs) && k.subject_refs.some((r) => !allowed.has(r)))
      problems.push(`${at} → subject_refs 的每一项都必须出现在 interaction_refs 里`);
  });
  if (blank(c.rationale)) problems.push("Rationale 是空的");
  else if (c.rationale.length > 2048) problems.push("Rationale 超过 2048 字");
  if (reason.length > 1200) problems.push("理由超过 1200 字");
  if (problems.length)
    throw new Error("无法保存，请先修正：\n· " + problems.join("\n· "));
}
function defaultRelationshipSupport(content) {
  const { interactions, authorizations } = relationshipEndpoints();
  const a = authorizations.find((e) => e.revision_ref === content.authorization_ref);
  const i = interactions.find((e) => e.revision_ref === content.interaction_ref);
  return [...endpointSupportChoices(a, "authorization"), ...endpointSupportChoices(i, "interaction")].map(([ref]) => ref);
}
function referenceOptions(path) {
  if (state.kind === "relationship") {
    const content = state.draft?.contents[0] || selected()?.content;
    const snapshot = state.page.packet.evidence;
    const interaction = snapshot.interactions.find(
      (e) => e.revision_ref === content?.interaction_ref,
    );
    const authorization = snapshot.authorizations.find(
      (e) => e.revision_ref === content?.authorization_ref,
    );
    if (/(^|\/)interaction_ref$/.test(path))
      return snapshot.interactions.map((e) => [e.revision_ref, "交互 " + endpointLabel(e)]);
    if (/(^|\/)authorization_ref$/.test(path))
      return snapshot.authorizations.map((e) => [e.revision_ref, "规定 " + endpointLabel(e)]);
    if (/\/support_refs\/\d+$/.test(path))
      return [
        ...endpointSupportChoices(authorization, "authorization"),
        ...endpointSupportChoices(interaction, "interaction"),
      ];
    if (/\/(interaction_refs|subject_refs|basis_refs)\/\d+$/.test(path)) {
      const endpoint = path.includes("/basis_refs/")
        ? authorization
        : interaction;
      const result = [["", "整个动作 / 整条规定"]];
      function visit(value, p = "") {
        if (value && typeof value === "object")
          for (const [k, v] of Object.entries(value)) {
            const next =
              p + "/" + k.replaceAll("~", "~0").replaceAll("/", "~1");
            result.push([next, next]);
            visit(v, next);
          }
      }
      visit(endpoint?.content);
      return result;
    }
  }
  if (/\/observation_refs\/\d+$/.test(path))
    return [
      ...supportSources().flatMap((s) =>
        (s.observations || []).map((o) => [o.alias, o.kind]),
      ),
      ...(state.draft?.source_observations || []).map((o) => [
        o.alias,
        o.path + ":" + o.start_line,
      ]),
    ];
  if (state.kind === "authorization" && path.endsWith("/source"))
    return state.page.packet.sources.sources.map((s) => [s.alias, s.path]);
  return [];
}
function collectionTitle(name, item, index) {
  const singular =
    {
      realizations: "Realization",
      components: "Component",
      segments: "Segment",
      counterparts: "Counterpart",
      materials: "Material",
      bindings: "Participation",
      constraints: "范围限定",
      source_roles: "原文作用",
      behavioral_relevance: "行为相关性",
      qualifiers: "Qualifier",
    }[name] || pretty(name.replace(/s$/, ""));
  const text = (v) =>
    typeof v === "string"
      ? v
      : v && typeof v.value === "string"
        ? v.value
        : null;
  const parts =
    name === "realizations"
      ? [item.form, item.entry]
      : [
          item.description,
          item.entity,
          item.item,
          item.kind,
          item.role,
          item.restriction,
          item.relation,
        ];
  const description = parts.map(text).filter(Boolean).join(" · ");
  return `${singular} · ${description || item.local_id || index + 1}`;
}
function field(name, value, schema, root, assign, path, editable, depth = 0) {
  schema = dereference(schema, root);
  const box = element("div", undefined, "field");
  box.dataset.field = path;
  const heading = element("div", undefined, "field-label");
  if (name) heading.append(element("span", pretty(name)));
  if (name) box.append(heading);
  if (
    value &&
    typeof value === "object" &&
    (value.support || value.observation_refs || value.source)
  ) {
    heading.append(
      button("Evidence", () => showEvidence(value), "evidence-link"),
    );
  }
  if (/\/support_refs\/\d+$/.test(path))
    heading.append(
      button(
        "Evidence",
        () => showEvidence({ support_refs: [value] }),
        "evidence-link",
      ),
    );
  const options = variants(schema, root);
  if (editable && options.length > 1) {
    const type = element("select");
    type.setAttribute("aria-label", pretty(name) + " value type");
    for (const item of options) {
      const s = dereference(item, root);
      const o = element("option", s.type || s.title);
      o.value = String(options.indexOf(item));
      type.append(o);
    }
    type.value = String(
      Math.max(
        0,
        options.findIndex(
          (s) => dereference(s, root).type === valueType(value),
        ),
      ),
    );
    type.addEventListener("change", () => {
      assign(defaultValue(options[Number(type.value)], root));
      changed();
      renderObject();
    });
    heading.append(type);
    schema = dereference(options[Number(type.value)], root);
  } else
    schema = dereference(
      options.find((s) => dereference(s, root).type === valueType(value)) ||
        options[0],
      root,
    );
  if (!name && heading.childNodes.length) box.append(heading);
  if (value === null && !editable) {
    box.append(
      element("div", "未填 / 不确定", "field-value empty"),
    );
    return box;
  }
  if (value === null) {
    box.append(
      element(
        "div",
        "没有值，改一下取值类型才能填写。",
        "muted",
      ),
    );
    return box;
  }
  if (Array.isArray(value)) {
    box.classList.add("collection");
    if (name) heading.append(element("span", `${value.length} items`, "muted"));
    value.forEach((item, index) => {
      const structured = item !== null && typeof item === "object";
      const title = structured ? collectionTitle(name, item, index) : "";
      const [row, body] = structured
        ? group(title, editable)
        : [element("div", undefined, "list-value"), null];
      if (structured) {
        row.classList.add("collection-card");
        row.setAttribute("aria-label", title);
        if (item.local_id)
          body.append(element("div", `Reference: ${item.local_id}`, "muted"));
      }
      const target = body || row;
      const child = field(
        "",
        item,
        schema.items || {},
        root,
        (v) => {
          value[index] = v;
        },
        `${path}/${index}`,
        editable,
        depth + 1,
      );
      target.append(child);
      // A primitive has no redundant numbered heading; reference evidence stays accessible.
      if (editable)
        target.append(
          button(
            "删除这一项",
            () => {
              value.splice(index, 1);
              changed();
              renderObject();
            },
            "remove-item",
          ),
        );
      box.append(row);
    });
    if (editable)
      box.append(
        button("+ 添加一项", () => {
          const item = defaultValue(schema.items || {}, root);
          // A new scope constraint starts on the whole interaction and the whole
          // declaration ("" pointers); the server rejects empty reference lists.
          if (/\/target_scope\/constraints$/.test(path) && item && typeof item === "object") {
            item.subject_refs = [""];
            item.basis_refs = [""];
          }
          value.push(item);
          changed();
          renderObject();
        }),
      );
    else if (!value.length)
      box.append(element("div", "无", "field-value empty"));
  } else if (typeof value === "object") {
    if (
      !editable &&
      "presence" in value &&
      "resolution" in value &&
      "value" in value
    ) {
      box.append(
        element(
          "div",
          value.value === null
            ? "未记录"
            : Array.isArray(value.value)
              ? value.value.join(", ")
              : String(value.value),
          "field-value",
        ),
      );
      box.append(
        element(
          "div",
          [value.presence, value.resolution, ...(value.value_role || [])]
            .filter(Boolean)
            .join(" · "),
          "muted",
        ),
      );
      if (value.note) box.append(element("p", value.note, "muted"));
      return box;
    }
    box.classList.add("object-fields");
    const priority = [
      "description",
      "performed_by",
      "form",
      "entry",
      "kind",
      "roles",
      "entity",
      "item",
      "value",
      "presence",
      "resolution",
      "value_role",
    ];
    for (const key of [
      ...priority.filter((k) => k in value),
      ...Object.keys(value).filter((k) => !priority.includes(k)),
    ]) {
      if (key === "local_id" && !editable && !name) continue;
      const child = value[key];
      const node = field(
        key,
        child,
        schema.properties?.[key] || {},
        root,
        (v) => {
          value[key] = v;
        },
        `${path}/${key}`,
        editable,
        depth + 1,
      );
      if (["support", "grouping", "primary_support"].includes(key)) {
        const [wrap, body] = group("依据", false);
        body.append(node);
        if (editable)
          body.append(
            button("把选中的原文行加为依据", () =>
              attachSource(value, key),
            ),
          );
        box.append(wrap);
      } else box.append(node);
    }
  } else if (editable) {
    let input;
    const referenceChoices = referenceOptions(path);
    if (referenceChoices.length) {
      input = element("select");
      if (!referenceChoices.some(([ref]) => ref === value)) {
        const o = element("option", value || "选择一个引用…");
        o.value = value;
        input.append(o);
      }
      for (const [ref, title] of referenceChoices) {
        const o = element("option", state.kind === "relationship" ? title : title + " · " + ref.slice(-12));
        o.value = ref;
        input.append(o);
      }
      input.value = value;
    } else if (schema.enum) {
      input = element("select");
      const blank = element("option", "Choose…");
      blank.value = "";
      input.append(blank);
      for (const option of schema.enum) {
        const o = element("option", String(option));
        o.value = String(option);
        input.append(o);
      }
      input.value = String(value);
    } else if (typeof value === "number") {
      input = element("input");
      input.type = "number";
      input.value = value;
    } else if (typeof value === "boolean") {
      input = element("input");
      input.type = "checkbox";
      input.checked = value;
    } else {
      input = element("textarea");
      input.rows = String(value).length > 120 ? 3 : 2;
      input.value = String(value);
    }
    input.setAttribute("aria-label", path);
    input.addEventListener("input", () => {
      assign(
        typeof value === "number"
          ? Number(input.value)
          : typeof value === "boolean"
            ? input.checked
            : input.value,
      );
      if (
        state.kind === "relationship" &&
        state.draft &&
        /(^|\/)(interaction_ref|authorization_ref)$/.test(path)
      ) {
        const draftContent = state.draft.contents[0];
        draftContent.support_refs = defaultRelationshipSupport(draftContent);
        changed();
        renderObject();
        return;
      }
      changed();
    });
    box.append(input);
  } else {
    box.append(
      element(
        "div",
        String(value) || "未指定",
        "field-value" + (value === "" ? " empty" : ""),
      ),
    );
  }
  return box;
}
function contentEditor(content, editable, schema) {
  const container = element("div");
  const root = schema || relationshipSchema();
  const priority = [
    "operation",
    "summary",
    "normative_effect",
    "governed_action",
    "applicability",
    "target_scope",
    "rationale",
    "counterparts",
    "realizations",
    "materials",
    "bindings",
    "authority",
    "decision_protocol",
    "lifecycle",
    "context",
    "external_relevance",
    "uncertainty",
    "open_questions",
  ];
  for (const key of [
    ...priority.filter((k) => k in content),
    ...Object.keys(content).filter((k) => !priority.includes(k)),
  ]) {
    const value = content[key];
    const [wrap, body] = group(
      pretty(key),
      [
        "operation",
        "summary",
        "normative_effect",
        "governed_action",
        "applicability",
        "target_scope",
      ].includes(key),
    );
    body.append(
      field(
        key,
        value,
        root.properties?.[key] || {},
        root,
        (v) => {
          content[key] = v;
        },
        `/${key}`,
        editable,
      ),
    );
    if (editable && ["grouping", "primary_support"].includes(key))
      body.append(
        button("把选中的原文行加为依据", () =>
          attachSource(content, key),
        ),
      );
    if (
      ["schema", "interaction_ref", "authorization_ref"].includes(key) &&
      state.kind === "relationship"
    ) {
      body.replaceChildren(
        field(
          key,
          value,
          root.properties?.[key] || {},
          root,
          () => {},
          `/${key}`,
          false,
        ),
      );
    }
    container.append(wrap);
  }
  return container;
}
function relationshipSchema() {
  const refs = { type: "array", items: { type: "string" } };
  return {
    type: "object",
    properties: {
      applicability: {
        type: "string",
        enum: ["applies", "does_not_apply", "unresolved"],
      },
      target_scope: {
        type: "object",
        properties: {
          interaction_refs: refs,
          constraints: {
            type: "array",
            items: {
              type: "object",
              properties: {
                subject_refs: refs,
                restriction: { type: "string" },
                basis_refs: refs,
              },
            },
          },
        },
      },
      support_refs: refs,
      rationale: { type: "string" },
    },
  };
}
function renderObject() {
  renderSourceCitations();
  const row = selected();
  const draft = state.draft;
  $("comparison").hidden = true;
  $("editor").hidden = false;
  $("editor").replaceChildren();
  $("audit").replaceChildren();
  $("endpoints").replaceChildren();
  renderSuggestions(row, draft);
  $("reason").value = draft?.reason || "";
  $("object-heading").textContent = draft
    ? `${pretty(draft.change)} · 草稿`
    : row
      ? String(label(row.content))
      : "请选择一项";
  $("object-status").replaceChildren(
    ...(row
      ? [
          ...(state.kind === "relationship"
            ? [scopeBadge(row.content.applicability)]
            : []),
          reviewBadge(row),
        ]
      : []),
  );
  if (state.kind === "relationship")
    $("editor").append(
      element(
        "p",
        "“适用 / 不适用 / 说不清”判断的是这条规定管不管这个动作；你是否接受这条判断，单独记录。",
        "scope-explanation",
      ),
    );
  $("lineage").textContent = row
    ? `Revision ${rows().indexOf(row) + 1} · ${row.change_kind || row.origin?.kind || "proposal"} · ${row.revision_id.slice(-10)}`
    : "";
  $("save").hidden = !draft;
  $("save-accept").hidden = !draft || state.kind !== "relationship";
  $("draft-hint").hidden = !draft;
  $("discard").hidden = !draft;
  const previousDecision =
    row && state.page.packet.view.decisions[row.revision_id];
  const canCorrect =
    state.page.mode === "assisted-review" && previousDecision;
  for (const id of ["accept", "reject", "defer"]) {
    $(id).hidden = !!draft || !row;
    $(id).textContent = canCorrect ? `改为${pretty(id)}` : pretty(id);
    $(id).disabled = !!canCorrect && previousDecision.decision === id;
  }
  for (const id of ["edit", "split", "diff"]) $(id).disabled = !row || !!draft;
  $("reject-na").hidden = !!draft || !row || state.kind !== "relationship";
  if (draft && draft.basis !== state.page.basis && draftParentsPresent(draft)) {
    draft.basis = state.page.basis;
    saveDraft();
  }
  if (state.kind === "relationship" && (draft || row))
    renderEndpoints(draft?.contents[0] || row.content);
  const contents = draft?.contents || (row ? [row.content] : []);
  contents.forEach((content, index) => {
    if (draft?.change === "split")
      $("editor").append(element("h3", `Replacement ${index + 1}`));
    $("editor").append(contentEditor(content, !!draft, state.page.form_schema));
  });
  if (draft?.change === "split")
    $("editor").append(
      button("再加一个替代版本", () => {
        draft.contents.push(clone(draft.contents[0]));
        changed();
        renderObject();
      }),
    );
  if (row) {
    const [wrap, body] = group("完整版本和审核记录");
    body.append(element("pre", JSON.stringify(row, null, 2)));
    $("audit").append(wrap);
    const decision = state.page.packet.view.decisions[row.revision_id];
    if (decision)
      $("audit").append(
        element(
          "p",
          `上次决定：${pretty(decision.decision)} · ${decision.author || decision.reviewer || ""} · ${decision.reason}`,
          "muted",
        ),
      );
  }
}
function begin(change) {
  if (state.draft && !confirm("替换当前的本地草稿？")) return;
  let row = selected();
  if (state.kind === "relationship" && change === "edit" && row) {
    // Editing the parent again would create a competing sibling; continue on the
    // pending edit instead.
    const child = rows().find(
      (r) =>
        r.parent_revision_ref === row.revision_id &&
        !state.page.packet.view.decisions[r.revision_id],
    );
    if (child) {
      select(child.revision_id);
      row = child;
      message("这条已有一个未决定的修改版本，改为在它上面继续编辑。");
    }
  }
  if (change === "merge" && state.checked.size < 2)
    throw new Error("请先在列表里勾选至少两项。");
  const parents =
    change === "add"
      ? []
      : change === "merge"
        ? [...state.checked]
        : row
          ? [row.revision_id]
          : [];
  if (change !== "add" && !parents.length) return;
  let content;
  if (change === "add") {
    if (state.kind === "relationship") {
      const snapshot = state.page.packet.evidence;
      if (!snapshot.interactions.length || !snapshot.authorizations.length)
        throw new Error("需要先有已接受的动作和规定。");
      content = {
        schema: "reconstructed-spec-relationship-content/1",
        interaction_ref: snapshot.interactions[0].revision_ref,
        authorization_ref: snapshot.authorizations[0].revision_ref,
        applicability: "unresolved",
        target_scope: { interaction_refs: [""], constraints: [] },
        support_refs: [],
        rationale: "",
      };
      content.support_refs = defaultRelationshipSupport(content);
    } else {
      content = defaultValue(state.page.form_schema, state.page.form_schema);
      const used = new Set(rows().map((r) => r.content.local_id));
      let n = 1;
      while (used.has((state.kind === "authorization" ? "D" : "c") + n)) n++;
      content.local_id = (state.kind === "authorization" ? "D" : "c") + n;
    }
  } else
    content = clone(rows().find((r) => r.revision_id === parents[0]).content);
  state.draft = {
    basis: state.page.basis,
    change,
    parents,
    contents: change === "split" ? [content, clone(content)] : [content],
    source_observations: [],
    reason: "",
  };
  if (change === "merge")
    message(
      "合并以第一项为底稿，请把其他各项的内容和依据手动并进来。",
    );
  else
    message(
      "这是本地草稿。“只保存”会生成一个待审的新版本，“保存并接受”一步完成。",
    );
  saveDraft();
  renderObject();
}
async function submit(decision, acceptAfterSave = false) {
  if (state.busy) {
    message("正在处理上一个操作，请稍候…");
    return;
  }
  // A reason is optional; the default records that the reviewer confirmed it.
  const reason = $("reason").value.trim() || DEFAULT_REASON;
  if (state.draft && state.kind === "relationship")
    checkRelationshipDraft(state.draft.contents[0], reason);
  const draft = state.draft;
  const before = new Set(rows().map((r) => r.revision_id));
  const prior = state.selected;
  if (draft && draft.basis !== state.page.basis) {
    if (!draftParentsPresent(draft))
      throw new Error("草稿基于的那条已不在当前页面上，请放弃草稿后重新修改。");
    draft.basis = state.page.basis;
  }
  const previousDecision = state.page.packet.view.decisions[prior];
  const correction =
    !draft && state.page.mode === "assisted-review" && previousDecision;
  if (draft && state.kind === "relationship") {
    const c = draft.contents[0];
    const allowed = new Set(defaultRelationshipSupport(c));
    const pairRefs = new Set(
      [
        relationshipEndpoints().authorizations.find((e) => e.revision_ref === c.authorization_ref),
        relationshipEndpoints().interactions.find((e) => e.revision_ref === c.interaction_ref),
      ]
        .filter(Boolean)
        .flatMap((e) => e.support_records.map((r) => r.support_ref)),
    );
    const foreign = (c.support_refs || []).filter((r) => !pairRefs.has(r));
    if (foreign.length)
      throw new Error(
        `有 ${foreign.length} 条依据不属于这一对规定和动作，请在“依据”里删掉后再保存。`,
      );
    if (!(c.support_refs || []).length) c.support_refs = bestSupport(c, allowed);
    saveDraft();
  }
  const action = draft
    ? state.kind === "relationship"
      ? {
          kind: "proposal",
          content: draft.contents[0],
          parent_revision_ref: draft.parents[0] || null,
          reason,
        }
      : {
          kind: "revision",
          change: draft.change,
          parents: draft.parents,
          contents: draft.contents,
          source_observations: draft.source_observations,
          reason,
        }
    : {
        kind: correction ? "correct-decision" : "decision",
        subject: prior,
        decision,
        reason,
        ...(correction
          ? { corrects_event_ref: previousDecision.event_id || previousDecision.event_ref }
          : {}),
      };
  await busy(async () => {
    try {
      await api("/api/action", {
        basis: state.page.basis,
        kind: state.kind,
        action,
        human_confirmed: true,
      });
    } finally {
      state.pages.clear();
    }
    localStorage.removeItem(draftKey());
    state.draft = null;
    await load(state.kind, prior);
    let accepted = false;
    if (draft) {
      state.selected =
        rows().find((r) => !before.has(r.revision_id))?.revision_id || prior;
      if (acceptAfterSave && state.selected !== prior) {
        try {
          await api("/api/action", {
            basis: state.page.basis,
            kind: state.kind,
            action: { kind: "decision", subject: state.selected, decision: "accept", reason },
            human_confirmed: true,
          });
        } finally {
          state.pages.clear();
        }
        await load(state.kind, state.selected);
        accepted = true;
      }
      renderList();
      renderObject();
    }
    message(
      accepted
        ? "已保存并接受。"
        : draft
          ? "已保存为新版本（追加在列表最后），现在已选中它，请对它点 Accept 或 Reject。"
          : "已记录。",
    );
  });
}
function showDiff() {
  const row = selected();
  if (!row) return;
  const parents =
    row.parent_revision_refs || [row.parent_revision_ref].filter(Boolean);
  const choices = rows().filter((r) => r.revision_id !== row.revision_id);
  $("comparison").replaceChildren();
  $("comparison").hidden = false;
  $("editor").hidden = true;
  const select = element("select");
  select.setAttribute("aria-label", "与哪个版本比较");
  for (const r of choices) {
    const o = element(
      "option",
      `Revision ${rows().indexOf(r) + 1}: ${label(r.content)}`,
    );
    o.value = r.revision_id;
    select.append(o);
  }
  select.value = parents[0] || choices[0]?.revision_id || "";
  const result = element("div");
  function compare() {
    result.replaceChildren();
    const prior = rows().find((r) => r.revision_id === select.value)?.content;
    if (!prior) {
      result.append(element("p", "没有别的版本可比较。"));
      return;
    }
    const a = flatten(prior),
      b = flatten(row.content);
    let count = 0;
    for (const path of new Set([...Object.keys(a), ...Object.keys(b)])) {
      if (JSON.stringify(a[path]) === JSON.stringify(b[path])) continue;
      count++;
      const r = element("div", undefined, "diff-row");
      r.append(
        element("div", path, "diff-path"),
        element("div", JSON.stringify(a[path]) ?? "(missing)"),
        element("div", JSON.stringify(b[path]) ?? "(missing)"),
      );
      result.append(r);
    }
    if (!count)
      result.append(element("p", "内容没有差别。"));
  }
  select.addEventListener("change", compare);
  $("comparison").append(
    element("p", "左：比较的版本 · 右：当前选中的版本"),
    select,
    result,
    button("返回", () => {
      $("comparison").hidden = true;
      $("editor").hidden = false;
    }),
  );
  compare();
}
function flatten(value, path = "", result = {}) {
  if (value && typeof value === "object" && Object.keys(value).length)
    for (const [k, v] of Object.entries(value))
      flatten(v, path + "/" + k, result);
  else result[path] = value;
  return result;
}
function renderEndpoints(content) {
  const snap = state.page.packet.evidence;
  const grid = element("div", undefined, "endpoint-grid");
  for (const kind of ["interaction", "authorization"]) {
    const list =
      snap[kind === "interaction" ? "interactions" : "authorizations"];
    const ref = content[kind + "_ref"];
    const match = list.find((r) => r.revision_ref === ref);
    const [wrap, body] = group(pretty(kind) + " endpoint", true);
    if (state.draft) {
      const picker = element("select");
      picker.setAttribute("aria-label", kind + " endpoint");
      if (!match) {
        const old = element(
          "option",
          "旧版本，请改选当前已接受的版本",
        );
        old.value = ref;
        picker.append(old);
      }
      for (const row of list) {
        const o = element("option", String(label(row.content)));
        o.value = row.revision_ref;
        picker.append(o);
      }
      picker.value = ref;
      picker.addEventListener("change", () => {
        content[kind + "_ref"] = picker.value;
        // Evidence must belong to the chosen pair; refill it from both endpoints.
        content.support_refs = defaultRelationshipSupport(content);
        changed();
        renderObject();
      });
      body.append(picker);
    }
    if (match) {
      body.append(element("p", String(label(match.content))));
      const [full, fields] = group("动作和规定的内容及依据");
      fields.append(
        contentEditor(match.content, false, null),
        element("pre", JSON.stringify(match.field_support, null, 2)),
      );
      body.append(full);
    } else
      body.append(
        element(
          "p",
          "这个动作或规定已不是当前版本，可以用“迁移失效的对应关系”或修改时改选当前版本。",
          "muted",
        ),
      );
    grid.append(wrap);
  }
  $("endpoints").append(
    grid,
    element(
      "p",
      "“适用”不表示允许；范围不会给动作增加内容。",
      "muted",
    ),
  );
}
async function showSource(path, start = 0, end = 0) {
  if (state.sourceDocument?.path !== path) closeSourceCitations();
  const content = await api(
    "/api/source?" + new URLSearchParams({ kind: state.kind, path }),
  );
  $("source-file").value = path;
  state.sourceDocument = content;
  const lines = content.text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  $("source").replaceChildren(
    ...lines.map((line, index) => {
      const n = index + 1;
      const row = element(
        "div",
        undefined,
        "source-line" + (n >= start && n <= end ? " highlight" : ""),
      );
      row.id = "source-line-" + n;
      const number = element("span", String(n), "line-number");
      number.addEventListener("click", (event) => {
        if (event.shiftKey) $("source-end").value = n;
        else {
          $("source-start").value = n;
          $("source-end").value = n;
        }
      });
      row.append(number, element("code", line));
      return row;
    }),
  );
  renderSourceCitations();
  if (start) {
    $("source-start").value = start;
    $("source-end").value = end;
    $("source-line-" + start)?.scrollIntoView({ block: "center" });
  }
}
function visibleCitations() {
  return (state.sourceDocument?.citations || []).filter(
    (c) =>
      $("citations-" + c.kind).checked &&
      ($("citations-history").checked ||
        !["rejected", "superseded"].includes(c.status)),
  );
}
function sourceCitationsAt(line) {
  return visibleCitations().filter(
    (c) => c.start_line <= line && c.end_line >= line,
  );
}
function citationTitle(citations) {
  const unique = [
    ...new Map(citations.map((c) => [c.revision_ref, c])).values(),
  ];
  return unique
    .map(
      (c) =>
        `${pretty(c.kind)} · ${pretty(c.status)} · ${c.change_kind === "extraction" ? "Original proposal" : "Human revision"} · ${c.description}`,
    )
    .join("\n");
}
function renderSourceCitations() {
  if (!state.sourceDocument) return;
  const citations = visibleCitations(),
    starts = new Map(),
    ends = new Map();
  const selectedRef = state.draft ? null : state.selected;
  for (const citation of citations) {
    for (const [events, line] of [
      [starts, citation.start_line],
      [ends, citation.end_line + 1],
    ]) {
      if (!events.has(line)) events.set(line, []);
      events.get(line).push(citation);
    }
  }
  const active = { interaction: 0, authorization: 0, selected: 0 };
  $("source")
    .querySelectorAll(".source-line")
    .forEach((row, index) => {
      const line = index + 1;
      for (const [events, amount] of [
        [ends, -1],
        [starts, 1],
      ])
        for (const c of events.get(line) || []) {
          active[c.kind] += amount;
          if (c.kind === state.kind && c.revision_ref === selectedRef)
            active.selected += amount;
        }
      row.classList.toggle("cited-interaction", active.interaction > 0);
      row.classList.toggle("cited-authorization", active.authorization > 0);
      row.classList.toggle("cited-selected", active.selected > 0);
      row.classList.toggle(
        "citation-boundary",
        starts.has(line) && active.interaction + active.authorization > 0,
      );
      let marker = row.querySelector(".citation-marker");
      if (active.interaction + active.authorization === 0) {
        marker?.remove();
        return;
      }
      if (!marker) {
        marker = button(
          "",
          () => toggleSourceCitations(line),
          "citation-marker",
        );
        row.insertBefore(marker, row.querySelector("code"));
        for (const event of ["mouseenter", "focus"])
          marker.addEventListener(event, () => {
            marker.title = citationTitle(sourceCitationsAt(line));
          });
      }
      marker.textContent = [
        active.interaction ? "I" : "",
        active.authorization ? "A" : "",
      ]
        .filter(Boolean)
        .join("·");
      marker.setAttribute(
        "aria-label",
        `第 ${line} 行被引用：动作 ${active.interaction} 处，规定 ${active.authorization} 处`,
      );
      marker.setAttribute("aria-controls", "evidence");
      marker.setAttribute(
        "aria-expanded",
        String(
          state.citationFocus?.path === state.sourceDocument.path &&
            state.citationFocus.line === line,
        ),
      );
    });
  const revisions = new Set(citations.map((c) => c.revision_ref));
  $("citation-notice").textContent =
    `${revisions.size} 个版本引用了这个文件；颜色越深表示是当前选中的版本。`;
}
function closeSourceCitations(restoreFocus = false) {
  const old = state.citationFocus;
  state.citationFocus = null;
  const panel = $("evidence");
  panel.classList.remove("citation-list-open");
  if (old)
    panel.replaceChildren(
      element(
        "p",
        "点原文旁的标记或字段的“依据”查看引用。",
        "muted",
      ),
    );
  $("source")
    .querySelectorAll(".citation-marker")
    .forEach((marker) => marker.setAttribute("aria-expanded", "false"));
  if (restoreFocus && old?.path === state.sourceDocument?.path)
    $("source-line-" + old.line)
      ?.querySelector(".citation-marker")
      ?.focus();
}
function toggleSourceCitations(line) {
  if (
    state.citationFocus?.path === state.sourceDocument.path &&
    state.citationFocus.line === line
  )
    closeSourceCitations();
  else showSourceCitations(line);
}
function citationFieldSummary(fields) {
  // Group existing field paths for display only; do not infer evidence roles.
  const groups = new Map();
  for (const field of fields) {
    const parts = field
      .split("/")
      .slice(1)
      .map((p) => p.replaceAll("~1", "/").replaceAll("~0", "~"));
    while (
      parts.length &&
      (/^\d+$/.test(parts.at(-1)) ||
        ["support", "observation_refs", "source_ref"].includes(parts.at(-1)))
    )
      parts.pop();
    const names = parts.filter((p) => !/^\d+$/.test(p));
    const root = pretty(names[0] || "source_reference");
    if (!groups.has(root)) groups.set(root, new Set());
    if (names.length > 1)
      groups.get(root).add(names.slice(1).map(pretty).join(" › "));
  }
  const order = [
    "Operation",
    "所管的动作",
    "Counterparts",
    "Materials",
    "Realizations",
    "Bindings",
    "Authority",
    "决定方式",
    "Lifecycle",
    "Context",
  ];
  const rank = (name) =>
    order.includes(name) ? order.indexOf(name) : order.length;
  return (
    [...groups]
      .sort(([a], [b]) => rank(a) - rank(b))
      .map(
        ([root, names]) =>
          `${root}${names.size ? ": " + [...names].join(", ") : ""}`,
      )
      .join(" · ") || "整条引用，没有对应到具体字段"
  );
}
function showSourceCitations(line) {
  const path = state.sourceDocument.path;
  state.citationFocus = { path, line };
  renderSourceCitations();
  const entries = new Map();
  for (const c of sourceCitationsAt(line)) {
    if (!entries.has(c.revision_ref))
      entries.set(c.revision_ref, { ...c, fields: new Set() });
    for (const field of c.fields) entries.get(c.revision_ref).fields.add(field);
  }
  const panel = $("evidence");
  panel.classList.add("citation-list-open");
  const heading = element("div", undefined, "citation-heading");
  const close = button("×", () => closeSourceCitations(true), "citation-close");
  close.setAttribute("aria-label", "关闭");
  close.title = "关闭";
  heading.append(element("strong", `Candidates citing ${path}:${line}`), close);
  panel.replaceChildren(heading);
  for (const kind of ["interaction", "authorization"]) {
    const members = [...entries.values()].filter((c) => c.kind === kind);
    if (!members.length) continue;
    const states = new Set(members.map((c) => c.status));
    const sharedStatus = states.size === 1 ? pretty(members[0].status) : null;
    panel.append(
      element(
        "div",
        `${kind === "interaction" ? "动作" : "规定"}（${members.length}）${sharedStatus ? " · " + sharedStatus : " · 状态不一"}`,
        "citation-group-heading",
      ),
    );
    for (const c of members) {
      const section = element("section", undefined, "citation-entry");
      if (c.revision_ref === state.selected && c.kind === state.kind)
        section.classList.add("selected");
      const open = button(
        String(c.description || "打开"),
        () =>
          busy(async () => {
            const cached = state.pages.get(c.kind);
            await load(
              c.kind,
              c.revision_ref,
              !!cached && cached.basis !== c.review_basis,
            );
            if (state.selected !== c.revision_ref)
              throw new Error(
                "这个版本不在当前页面上，请先刷新。",
              );
            $("search").value = "";
            $("filter").value = "all";
            renderList();
            await showSource(path, c.start_line, c.end_line);
            showSourceCitations(line);
          }),
        "citation-open",
      );
      open.dataset.kind = c.kind;
      const title = element("div", undefined, "citation-object-title");
      title.append(open);
      if (!sharedStatus)
        title.append(element("span", pretty(c.status), "badge " + c.status));
      section.append(title);
      const summary = element(
        "div",
        citationFieldSummary(c.fields),
        "citation-field-summary",
      );
      summary.title = summary.textContent;
      section.append(summary);
      const [details, body] = group(`${c.fields.size} field refs · details`);
      body.append(
        element(
          "p",
          `${pretty(c.kind)} · ${pretty(c.status)} · ${c.change_kind === "extraction" ? "Original proposal" : "Human " + c.change_kind + " revision"}`,
        ),
      );
      body.append(
        element("div", `Exact revision: ${c.revision_ref}`, "citation-field"),
      );
      if (c.fields.size)
        for (const field of c.fields)
          body.append(element("div", field, "citation-field"));
      else
        body.append(
          element(
            "p",
            "整条引用，没有对应到具体字段。",
            "muted",
          ),
        );
      section.append(details);
      panel.append(section);
    }
  }
  $("source-line-" + line)?.scrollIntoView({ block: "nearest" });
}
function supportSources() {
  return state.kind === "relationship"
    ? Object.values(state.page.packet.sources)
    : [state.page.packet.sources];
}
function findSpans(value) {
  const spans = [];
  const seen = new Set();
  function add(s) {
    const key = JSON.stringify([s.path, s.start_line, s.end_line]);
    if (!seen.has(key)) {
      seen.add(key);
      spans.push(s);
    }
  }
  function visit(node) {
    if (!node || typeof node !== "object") return;
    if (node.path && node.start_line && node.end_line) add(node);
    if (node.source && node.start_line) {
      for (const src of supportSources()) {
        const s = src.sources?.find((s) => s.alias === node.source);
        if (s) add({ ...node, path: s.path });
      }
    }
    for (const ref of [
      ...(node.observation_refs || []),
      ...(node.support_refs || []),
    ]) {
      for (const src of supportSources()) {
        const obs = src.observations?.find(
          (o) => o.alias === ref || o.id === ref,
        );
        for (const id of obs?.source_refs || [ref]) {
          const s = src.source_spans?.find(
            (s) => s.id === id || s.span_id === id,
          );
          if (s) add(s);
        }
      }
      const manual =
        state.draft?.source_observations.find((s) => s.alias === ref) ||
        selected()?.source_observations?.find((s) => s.alias === ref);
      if (manual) add(manual);
      if (state.kind === "relationship")
        for (const e of [
          ...state.page.packet.evidence.interactions,
          ...state.page.packet.evidence.authorizations,
        ]) {
          const record = e.support_records.find(
            (s) => s.support_ref === ref,
          )?.record;
          if (record?.path && record.start_line) add(record);
          const direct = e.source_spans.find((s) => s.span_id === ref);
          if (direct) add(direct);
          if (record?.observation_refs) visit(record);
        }
    }
    for (const v of Object.values(node))
      if (v && typeof v === "object")
        Array.isArray(v) ? v.forEach(visit) : visit(v);
  }
  visit(value);
  return spans;
}
function showEvidence(value) {
  closeSourceCitations();
  const panel = $("evidence");
  panel.replaceChildren(
    element("strong", "字段依据"),
  );
  const support = value.support || value;
  const spans = findSpans(support);
  if (support.rationale) panel.append(element("p", support.rationale));
  for (const s of spans)
    panel.append(
      button(
        `${s.path}:${s.start_line}–${s.end_line}`,
        () => showSource(s.path, s.start_line, s.end_line),
        "evidence-link-source",
      ),
    );
  if (!spans.length)
    panel.append(
      element(
        "p",
        "这条依据没有可直接定位的原文行，请看依据详情。",
        "muted",
      ),
    );
  const [wrap, body] = group("依据详情");
  body.append(element("pre", JSON.stringify(support, null, 2)));
  panel.append(wrap);
}
function attachSource(parent, key) {
  if (!state.sourceSelection)
    throw new Error(
      "先在左边选好原文行，再点“把这几行作为依据”。",
    );
  const selection = state.sourceSelection;
  if (state.kind === "interaction") {
    let entry = state.draft.source_observations.find(
      (s) =>
        s.path === selection.path &&
        s.start_line === selection.start_line &&
        s.end_line === selection.end_line,
    );
    if (!entry) {
      let n = 1;
      const used = new Set([
        ...supportSources().flatMap((s) =>
          (s.observations || []).map((o) => o.alias),
        ),
        ...rows().flatMap((r) =>
          (r.source_observations || []).map((o) => o.alias),
        ),
        ...state.draft.source_observations.map((o) => o.alias),
      ]);
      while (used.has("H" + n)) n++;
      entry = { alias: "H" + n, ...selection };
      state.draft.source_observations.push(entry);
    }
    parent[key] = {
      observation_refs: [entry.alias],
      rationale: parent[key]?.rationale || "",
    };
  } else if (state.kind === "authorization") {
    const src = state.page.packet.sources.sources.find(
      (s) => s.path === selection.path,
    );
    if (!src) throw new Error("这个源文件没有编号，不能引用。");
    parent[key] = [
      {
        source: src.alias,
        start_line: selection.start_line,
        end_line: selection.end_line,
      },
    ];
  }
  changed();
  renderObject();
  message(
    "已加为依据，请写明它如何支持这个字段。",
  );
}
for (const node of document.querySelectorAll("[data-kind]"))
  node.addEventListener("click", () =>
    busy(() => load(node.dataset.kind)).catch(failure),
  );
$("search").addEventListener("input", renderList);
$("show-map").addEventListener("click", () => {
  $("relationship-map").showModal();
  renderMap();
});
$("close-map").addEventListener("click", () => $("relationship-map").close());
$("map-reset").addEventListener("click", () => {
  state.mapFocus = null;
  renderMap();
});
for (const id of ["map-negatives", "map-proposals"])
  $(id).addEventListener("change", renderMap);
$("filter").addEventListener("change", renderList);
$("refresh").addEventListener("click", () =>
  busy(() => load(state.kind, state.selected, true)).catch(failure),
);
$("edit").addEventListener("click", () => {
  try {
    begin("edit");
  } catch (e) {
    failure(e);
  }
});
for (const change of ["add", "split", "merge"])
  $(change).addEventListener("click", () => {
    try {
      begin(change);
    } catch (e) {
      failure(e);
    }
  });
$("reason").addEventListener("input", saveDraft);
$("export-annotation").addEventListener("click", () =>
  busy(async () => {
    if (state.page.mode !== "reference-annotation") return;
    const exported = await api("/api/export");
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(exported, null, 2) + "\n"], {
        type: "application/json",
      }),
    );
    const link = element("a");
    link.href = url;
    link.download = `${state.page.packet.run_name}-reference-annotation.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message(
      "Exported current accepted annotations and unresolved/review accounts. Private source-bearing file; not adjudicated gold. Local unsaved drafts are not included.",
    );
  }).catch(failure),
);
$("save").addEventListener("click", () => submit().catch(failure));
$("save-accept").addEventListener("click", () =>
  submit(undefined, true).catch(failure),
);
for (const decision of ["accept", "reject", "defer"])
  $(decision).addEventListener("click", () => submit(decision).catch(failure));
$("discard").addEventListener("click", () => {
  if (confirm("放弃这份本地草稿？已接受的内容不受影响。")) {
    localStorage.removeItem(draftKey());
    state.draft = null;
    renderObject();
    message("已放弃草稿。");
  }
});
$("diff").addEventListener("click", showDiff);
$("source-file").addEventListener("change", () =>
  showSource($("source-file").value).catch(failure),
);
for (const kind of ["interaction", "authorization", "history"])
  $("citations-" + kind).addEventListener("change", () => {
    closeSourceCitations();
    renderSourceCitations();
    $("evidence").replaceChildren(
      element(
        "p",
        "引用筛选已更新。",
        "muted",
      ),
    );
  });
$("select-source").addEventListener("click", () => {
  const start = Number($("source-start").value),
    end = Number($("source-end").value);
  if (
    !Number.isSafeInteger(start) ||
    !Number.isSafeInteger(end) ||
    start < 1 ||
    end < start
  ) {
    failure(new Error("请选一个有效的行范围。"));
    return;
  }
  state.sourceSelection = {
    path: $("source-file").value,
    start_line: start,
    end_line: end,
  };
  message(
    "已选中这些行，可以在字段的“依据”里添加。",
  );
  showSource(state.sourceSelection.path, start, end).catch(failure);
});
// Batch endpoint review: explicit selection, listed confirmation, one atomic request.
$("select-shown-pending").addEventListener("click", () => {
  const pending = new Set(
    rows()
      .filter((r) => ["pending", "deferred", "edit_pending"].includes(status(r)))
      .map((r) => r.revision_id),
  );
  const visible = new Set(
    [...$("objects").querySelectorAll(".object-row button")].map(
      (b) => b.dataset.revision,
    ),
  );
  for (const id of pending) if (visible.has(id)) state.checked.add(id);
  renderList();
});
$("review-selected").addEventListener("click", () => {
  const byId = new Map(rows().map((r) => [r.revision_id, r]));
  const chosen = [...state.checked]
    .map((id) => byId.get(id))
    .filter((r) => r && ["pending", "deferred", "edit_pending"].includes(status(r)));
  if (!chosen.length) {
    message("请先勾选至少一条待审或暂缓的。", true);
    return;
  }
  const dialog = element("dialog", undefined, "relation-confirm");
  dialog.append(
    element("h2", `批量处理 ${chosen.length} 条`),
    element(
      "p",
      "下面列出全部勾选的条目（包括当前筛选之外的），同一个决定和理由会分别记到每一条上，一次完成。",
    ),
  );
  const list = element("div", undefined, "relation-confirm-list");
  for (const r of chosen)
    list.append(
      element(
        "p",
        `${label(r.content)} · ${pretty(status(r))}`,
      ),
    );
  const reasonLabel = element("label", "理由（可不填，所有条目共用）");
  const reason = element("textarea");
  reason.rows = 2;
  reasonLabel.append(reason);
  const error = element("p", "", "error");
  const actions = element("div", undefined, "relation-confirm-actions");
  for (const [value, title] of [
    ["accept", "全部接受"],
    ["reject", "全部拒绝"],
    ...(state.kind === "relationship"
      ? [["reject-not-applicable", "全部拒绝（不适用）"]]
      : []),
    ["defer", "全部暂缓"],
  ])
    actions.append(
      button(title, async () => {
        actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
        try {
          await busy(async () => {
            try {
              await api("/api/action", {
                basis: state.page.basis,
                kind: state.kind,
                action: {
                  kind: "batch-decision",
                  subjects: chosen.map((r) => r.revision_id),
                  decision: value,
                  reason: reason.value.trim() || DEFAULT_REASON,
                },
                human_confirmed: true,
              });
            } finally {
              state.pages.clear();
            }
            state.checked.clear();
            await load(state.kind);
            message(`已记录 ${chosen.length} 条决定。`);
          });
          dialog.close();
        } catch (e) {
          error.textContent = e.message;
        } finally {
          actions.querySelectorAll("button").forEach((b) => (b.disabled = false));
        }
      }),
    );
  actions.append(button("Cancel", () => dialog.close()));
  dialog.append(list, reasonLabel, error, actions);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
});
$("help").addEventListener("click", () => $("guide").showModal());
$("close-guide").addEventListener("click", () => $("guide").close());
document.addEventListener("keydown", (event) => {
  if (
    state.busy ||
    document.querySelector("dialog[open]") ||
    !$("relationship-overview").hidden
  )
    return;
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    submit(state.draft ? undefined : "accept").catch(failure);
    return;
  }
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName))
    return;
  if (event.key === "e") begin("edit");
  if (["j", "k"].includes(event.key)) {
    const list = rows();
    const i = list.findIndex((r) => r.revision_id === state.selected);
    const next = list[i + (event.key === "j" ? 1 : -1)];
    if (next) select(next.revision_id);
  }
});
busy(() => load()).catch(failure);

// Guided review: suggestions from the automatic result (src/remit/guided_review/review.py). Absent on the
// ordinary review server, where nothing below is shown.
function suggestionKey(row, table) {
  if (!row || !table) return null;
  if (table[row.revision_id]) return row.revision_id;
  const parents =
    row.parent_revision_refs || row.parents || [row.parent_revision_ref];
  return (parents || []).find((p) => p && table[p]) || null;
}
function fieldJudgment(key, field) {
  return state.suggestions?.judgments?.[`${key}|${field}`] || null;
}
function suggestionBadges(row) {
  const s = state.suggestions;
  if (!s) return [];
  if (state.kind === "authorization") {
    const v = s.declarations[suggestionKey(row, s.declarations)];
    return v
      ? [element("span", v.keep ? "复查：保留" : "复查：删除", "badge " + (v.keep ? "guided-keep" : "guided-drop"))]
      : [];
  }
  if (state.kind === "interaction") {
    const key = suggestionKey(row, s.fields);
    if (!key) return [];
    const open = s.fields[key].filter(
      (f) => f.confidence === "check" && !fieldJudgment(key, f.field),
    ).length;
    return open ? [element("span", `规则字段待确认 ${open}`, "badge guided-open")] : [];
  }
  return [];
}
const GUIDED_GLOSS = {
  agent: "agent", user: "用户", unknown: "不确定", invoked_tool: "被调用的工具",
  external_party: "外部一方", retrieval: "只读取",
  external_state_change: "修改外部状态", acquisition: "下载安装",
  package_constant: "包内常量", local_environment_or_configuration: "本地环境或配置",
  user_content: "用户提供的内容", prior_external_response: "前一次请求返回的结果",
  local_file: "本地文件", agent_generated: "agent 生成", exact: "锁定确切版本",
  range: "版本范围", none: "没有锁定", false: "没有发出去（只是对方返回的）",
};
const gloss = (v) => `${v}${GUIDED_GLOSS[String(v)] ? `（${GUIDED_GLOSS[String(v)]}）` : ""}`;
function renderSuggestions(row, draft) {
  const host = $("guided-suggestions");
  host.replaceChildren();
  const s = state.suggestions;
  if (!s || !row || draft) return;
  if (state.kind === "authorization") {
    const v = s.declarations[suggestionKey(row, s.declarations)];
    if (!v) return;
    const box = element("div", undefined, "guided-panel " + (v.keep ? "guided-keep" : "guided-drop"));
    box.append(
      element("h3", `复查意见：${v.keep ? "保留（算规定）" : "删除（不算规定）"}`),
      element("p", `${v.failed_test && v.failed_test !== "none" ? `[${v.failed_test}] ` : ""}${v.reason}`),
    );
    host.append(box);
    return;
  }
  if (state.kind !== "interaction") return;
  const key = suggestionKey(row, s.fields);
  if (!key) return;
  const fields = s.fields[key];
  const box = element("div", undefined, "guided-panel");
  box.append(
    element("h3", "规则给出的字段（导出时写入规格）"),
    element(
      "p",
      "前面几条容易出错，请逐条点“对”或“不对”；折叠里的几类在正式包上几乎全对，默认采用，看到错的再点“不对”。",
      "muted",
    ),
  );
  const line = (f) => {
    const j = fieldJudgment(key, f.field);
    const div = element("div", undefined, "guided-field" + (j ? ` guided-${j.verdict}` : f.confidence === "check" ? " guided-todo" : ""));
    div.append(
      element("div", `${f.label}：模型原来写 ${f.previous == null ? "（空）" : gloss(f.previous)} → 规则给 ${gloss(f.value)}`),
      element("div", `依据：${f.basis}${j ? ` · 你的判断：${j.verdict === "ok" ? "对" : `不对，应为 ${j.value ? gloss(j.value) : "模型原来的值"}`}` : ""}`, "muted"),
    );
    const send = async (verdict, value) => {
      try {
        state.suggestions = await api("/api/field-judgment", {
          interaction: key, field: f.field, verdict, value, note: "",
        });
        renderSuggestions(row, null);
        renderList();
      } catch (e) {
        failure(e);
      }
    };
    const allowed = state.suggestions.allowed || {};
    const choices =
      f.field === "operation.performed_by"
        ? allowed.performer
        : f.field === "effect_class"
          ? allowed.effect
          : f.field === "acquisition_pinning"
            ? allowed.pinning
            : allowed.origin;
    const pick = element("select");
    pick.append(new Option("模型原来的值", ""));
    for (const v of (choices || []).filter((v) => String(v) !== String(f.value)))
      pick.append(new Option(gloss(v), v));
    pick.hidden = true;
    const confirmWrong = button("确定", () => send("wrong", pick.value));
    confirmWrong.hidden = true;
    div.append(
      button("对", () => send("ok", "")),
      button("不对", () => {
        pick.hidden = confirmWrong.hidden = false;
        pick.focus();
      }),
      pick,
      confirmWrong,
    );
    return div;
  };
  const check = fields.filter((f) => f.confidence === "check");
  const rest = fields.filter((f) => f.confidence !== "check");
  check.forEach((f) => box.append(line(f)));
  if (rest.length) {
    const [wrap, body] = group(`其余 ${rest.length} 处（默认采用）`, false);
    rest.forEach((f) => body.append(line(f)));
    box.append(wrap);
  }
  host.append(box);
}
async function applyCheckToPending() {
  const s = state.suggestions;
  const pending = rows().filter((r) => ["pending", "deferred"].includes(status(r)));
  const keep = [], drop = [];
  for (const r of pending) {
    const v = s.declarations[suggestionKey(r, s.declarations)];
    if (v) (v.keep ? keep : drop).push(r.revision_id);
  }
  if (!keep.length && !drop.length) return message("没有带复查意见的待审规定。");
  if (!confirm(`按复查意见处理：接受 ${keep.length} 条，拒绝 ${drop.length} 条。不同意的请先单独处理。继续吗？`)) return;
  await busy(async () => {
    for (const [subjects, decision] of [[keep, "accept"], [drop, "reject"]]) {
      if (!subjects.length) continue;
      try {
        await api("/api/action", {
          basis: state.page.basis,
          kind: state.kind,
          action: { kind: "batch-decision", subjects, decision, reason: "按复查意见（审核者确认）" },
          human_confirmed: true,
        });
      } finally {
        state.pages.clear();
      }
      await load(state.kind);
    }
    message(`已按复查意见接受 ${keep.length} 条、拒绝 ${drop.length} 条。`);
  });
}
$("apply-check").addEventListener("click", () => applyCheckToPending().catch(failure));

// Reject a relationship revision and record its pair as not applicable in one step.
$("reject-na").addEventListener("click", () =>
  (async () => {
    const row = selected();
    const reason = $("reason").value.trim() || DEFAULT_REASON;
    if (!row) return;
    await busy(async () => {
      try {
        await api("/api/action", {
          basis: state.page.basis,
          kind: "relationship",
          action: { kind: "reject-not-applicable", subject: row.revision_id, reason },
          human_confirmed: true,
        });
      } finally {
        state.pages.clear();
      }
      await load("relationship", row.revision_id);
      message("已拒绝，并记为不适用。");
    });
  })().catch(failure),
);
