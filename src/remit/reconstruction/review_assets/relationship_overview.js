// Presentation only. Grouping never derives applicability or changes proposal content.
export function relationshipOverview({
  host,
  element,
  button,
  label,
  status,
  open,
  submit,
  close,
  migrate,
}) {
  let page,
    selected = new Set(),
    focus = null;
  const PAIR_STATUS = { unexamined: "未审", proposed: "待审", reviewed: "已审" };
  const words = {
    applies: "适用",
    does_not_apply: "不适用",
    unresolved: "说不清",
  };
  let records, pairs, endpoints, outstanding;
  const short = (value) =>
    value.length > 100 ? value.slice(0, 100) + "…" : value;
  function name(ref) {
    return endpoints.get(ref)?.name || "（找不到）";
  }
  function scope(row) {
    const target = row.content.target_scope;
    return [
      ...target.interaction_refs.filter(Boolean),
      ...target.constraints.map((c) => c.restriction),
    ].join(" · ");
  }
  function concerns(row, pair) {
    const result = [];
    if (row.content.applicability === "unresolved")
      result.push("说不清管不管");
    const target = row.content.target_scope;
    if (
      target.constraints.length ||
      target.interaction_refs.some((r) => r !== "")
    )
      result.push("有条件或范围，请看边界");
    if (currentRows(pair).length > 1)
      result.push("有多个范围或版本，请看是否重叠");
    if (!row.content.support_refs?.length)
      result.push("没有直接依据");
    return result;
  }
  function currentRows(pair) {
    return [
      ...new Set([
        ...pair.accepted_revision_refs,
        ...pair.outstanding_revision_refs,
      ]),
    ]
      .map((ref) => records.get(ref))
      .filter(Boolean);
  }
  function toggle(id, checked) {
    checked ? selected.add(id) : selected.delete(id);
  }
  function updateCount() {
    const node = host.querySelector("#relation-batch-review");
    node.textContent = `批量处理所选（${selected.size}）`;
    node.disabled = selected.size === 0;
    node.title =
      selected.size === 0
        ? "请先在下面勾选至少一条待审提议。"
        : "对勾选的条目统一做决定。";
  }
  function openRow(row) {
    open(row.revision_id);
  }
  function detail(row, pair, grouped = false) {
    const box = element("article", undefined, "relation-review-row");
    const heading = element("div", undefined, "relation-row-heading");
    if (outstanding.has(row.revision_id)) {
      const check = element("input");
      check.type = "checkbox";
      check.checked = selected.has(row.revision_id);
      check.setAttribute(
        "aria-label",
        `Select ${name(pair.authorization_ref)} → ${name(pair.interaction_ref)}: ${words[row.content.applicability]}`,
      );
      check.addEventListener("change", () => {
        toggle(row.revision_id, check.checked);
        updateCount();
      });
      heading.append(check);
    }
    heading.append(
      button(
        grouped
          ? name(pair.interaction_ref)
          : `${name(pair.authorization_ref)} → ${name(pair.interaction_ref)}`,
        () => openRow(row),
      ),
    );
    heading.append(
      element(
        "span",
        words[row.content.applicability],
        `scope-badge ${row.content.applicability}`,
      ),
      element("span", `状态：${status(row)}`, "badge"),
    );
    box.append(heading);
    const flags = concerns(row, pair);
    if (flags.length)
      box.append(element("p", flags.join(" · "), "relation-warning"));
    box.append(
      element(
        "p",
        `范围：${scope(row) || "整个动作"}`,
        "relation-scope",
      ),
    );
    const reason = element("details");
    reason.append(
      element("summary", short(row.content.rationale)),
      element("p", row.content.rationale),
    );
    box.append(
      reason,
      button("查看动作、规定和依据", () => openRow(row)),
    );
    return box;
  }
  function render() {
    host.replaceChildren();
    const toolbar = element("div", undefined, "relation-overview-heading");
    const intro = element("div");
    intro.append(
      element("h2", "对应关系审核"),
      element(
        "p",
        "1. 看矩阵  →  2. 审系统提议（漏的到“逐条审核”里新增）  →  3. 把剩下的组合收尾",
      ),
    );
    const batch = button("批量处理所选（0）", confirmBatch, "primary");
    batch.id = "relation-batch-review";
    toolbar.append(
      intro,
      batch,
      button("清空勾选", () => {
        selected.clear();
        render();
      }),
      button("逐条审核", () => open(null)),
    );
    const allOpen = page.packet.evidence.authorizations.reduce(
      (n, a) => n + openPairs(a.revision_ref).length,
      0,
    );
    const closeAll = button(
      `全部收尾（${allOpen}）`,
      confirmCloseAll,
      "relation-close",
    );
    closeAll.disabled = allOpen === 0;
    toolbar.append(closeAll);
    const stale = page.packet.view.accepted_relationships.filter(
      (a) => a.current_status === "stale",
    ).length;
    if (stale) {
      toolbar.append(
        button(`迁移失效的对应关系 (${stale})`, async () => {
          const reason = prompt(
            `把 ${stale} 条失效的对应关系迁移到修改后的动作或规定上，并接受。理由：`,
            "端点修改后沿用原判断",
          );
          if (!reason || !reason.trim()) return;
          try {
            await migrate(reason.trim());
          } catch (e) {
            alert(e.message);
          }
        }, "relation-close"),
      );
    }
    host.append(
      toolbar,
      element(
        "p",
        "“适用”表示这条规定管这个动作，不表示允许这样做；“未审”不等于“不适用”。",
        "relation-notice",
      ),
    );
    const matrix = element("table", undefined, "relation-matrix");
    const head = element("thead"),
      header = element("tr");
    header.append(element("th", "Declaration ↓ / Interaction →"));
    for (const endpoint of page.packet.evidence.interactions) {
      const th = element("th");
      th.scope = "col";
      th.append(
        button(name(endpoint.revision_ref), () => {
          focus = { interaction: endpoint.revision_ref };
          render();
        }),
      );
      th.firstChild.title = name(endpoint.revision_ref);
      header.append(th);
    }
    head.append(header);
    matrix.append(head);
    const body = element("tbody");
    const index = new Map(
      pairs.map((p) => [p.authorization_ref + ":" + p.interaction_ref, p]),
    );
    for (const auth of page.packet.evidence.authorizations) {
      const tr = element("tr"),
        th = element("th");
      th.scope = "row";
      th.append(
        button(name(auth.revision_ref), () => {
          focus = { authorization: auth.revision_ref };
          render();
        }),
      );
      th.firstChild.title = name(auth.revision_ref);
      const remaining = openPairs(auth.revision_ref);
      const blocked = pairs.filter(
        (p) =>
          p.authorization_ref === auth.revision_ref &&
          p.outstanding_revision_refs.length,
      ).length;
      const closeButton = button(
        `收尾（${remaining.length}）`,
        () => confirmClosure(auth.revision_ref),
        "relation-close",
      );
      closeButton.disabled = remaining.length === 0;
      closeButton.title = remaining.length
        ? blocked
          ? `把这条规定剩下的 ${remaining.length} 个组合记为“不适用”。还有 ${blocked} 个组合有待审提议，不包括在内。`
          : `把这条规定剩下的 ${remaining.length} 个组合记为“不适用”。`
        : "没有剩下的组合：每一组都已有判断或待审提议。";
      th.append(closeButton);
      tr.append(th);
      for (const interaction of page.packet.evidence.interactions) {
        const td = element("td");
        const pair = index.get(
          auth.revision_ref + ":" + interaction.revision_ref,
        );
        if (!pair) {
          td.textContent = "不在列表中";
          tr.append(td);
          continue;
        }
        const relevant = currentRows(pair);
        const values = [
          ...new Set(relevant.map((r) => r.content.applicability)),
        ];
        const cell = button(
          values.length
            ? values.map((v) => words[v]).join(" / ")
            : pair.status === "unexamined"
              ? "未审"
              : "还没有判断",
          () => {
            focus = { pair: pair.pair_id };
            render();
          },
          "relation-cell",
        );
        cell.classList.add(values.length === 1 ? values[0] : "mixed");
        cell.setAttribute(
          "aria-label",
          `${name(auth.revision_ref)} → ${name(interaction.revision_ref)}: ${cell.textContent}`,
        );
        cell.append(
          element(
            "small",
            relevant.length
              ? relevant.map((r) => status(r)).join(" / ")
              : PAIR_STATUS[pair.status] || pair.status,
          ),
        );
        if (relevant.some((r) => concerns(r, pair).length))
          cell.append(element("small", "◆ 请看范围或说不清的"));
        if (relevant.length > 1)
          cell.append(element("small", `${relevant.length} 个版本`));
        if (focus?.pair === pair.pair_id)
          cell.setAttribute("aria-pressed", "true");
        td.append(cell);
        tr.append(td);
      }
      body.append(tr);
    }
    matrix.append(body);
    const scroll = element("div", undefined, "relation-matrix-scroll");
    scroll.append(matrix);
    host.append(scroll);
    host.append(
      element(
        "p",
        `${pairs.length} 个组合 · ${pairs.filter((p) => p.status === "unexamined").length} 个未审 · ${outstanding.size} 条待审或暂缓。◆ 只是提醒留意，不代表有错。`,
        "muted",
      ),
    );
    const filtered = pairs.filter(
      (p) =>
        !focus ||
        focus.pair === p.pair_id ||
        focus.authorization === p.authorization_ref ||
        focus.interaction === p.interaction_ref,
    );
    if (focus) {
      host.append(
        button("显示全部组合", () => {
          focus = null;
          render();
        }),
      );
      for (const pair of filtered) {
        const current = currentRows(pair);
        if (!current.length)
          host.append(
            element(
              "p",
              `${name(pair.authorization_ref)} → ${name(pair.interaction_ref)}：${PAIR_STATUS[pair.status] || pair.status}`,
            ),
          );
        for (const row of current) host.append(detail(row, pair));
      }
    } else {
      const attention = [],
        negative = new Map();
      for (const pair of pairs)
        for (const row of currentRows(pair)) {
          if (!outstanding.has(row.revision_id)) continue;
          if (
            row.content.applicability !== "does_not_apply" ||
            concerns(row, pair).length
          )
            attention.push([row, pair]);
          else {
            const key = pair.authorization_ref;
            if (!negative.has(key)) negative.set(key, []);
            negative.get(key).push([row, pair]);
          }
        }
      const attentionGroup = element("details", undefined, "relation-group");
      attentionGroup.open = true;
      attentionGroup.append(
        element(
          "summary",
          `需要逐条看的：适用、有范围或说不清（${attention.length}）`,
        ),
      );
      for (const [row, pair] of attention)
        attentionGroup.append(detail(row, pair));
      host.append(attentionGroup);
      host.append(
        element("h3", "“不适用”提议，按规定分组"),
        element(
          "p",
          "分组只为方便比较，不会自动勾选。",
          "muted",
        ),
      );
      for (const [ref, members] of negative) {
        const group = element("details", undefined, "relation-group");
        const summary = element(
          "summary",
          `${short(name(ref))} · ${members.length} 条“不适用”提议待审`,
        );
        summary.title = name(ref);
        group.append(summary);
        const reasons = [
          ...new Set(members.map(([r]) => r.content.rationale.trim())),
        ];
        group.append(
          element(
            "p",
            reasons.length === 1
              ? `共同理由：${reasons[0]}`
              : `${reasons.length} 种不同的理由`,
          ),
        );
        group.append(
          button(`勾选这 ${members.length} 条`, () => {
            for (const [row] of members) selected.add(row.revision_id);
            group
              .querySelectorAll("input[type=checkbox]")
              .forEach((c) => (c.checked = true));
            updateCount();
          }),
        );
        for (const [row, pair] of members)
          group.append(detail(row, pair, true));
        host.append(group);
      }
    }
    updateCount();
  }
  function openPairs(authorizationRef) {
    // Open = no current accepted judgment and no pending/deferred proposal.
    return pairs.filter(
      (p) =>
        p.authorization_ref === authorizationRef &&
        !p.accepted_revision_refs.length &&
        !p.outstanding_revision_refs.length,
    );
  }
  function confirmClosure(authorizationRef) {
    const remaining = openPairs(authorizationRef);
    if (!remaining.length) return;
    const dialog = element("dialog", undefined, "relation-confirm");
    dialog.append(
      element("h2", `Close ${short(name(authorizationRef))}`),
      element(
        "p",
        `把这条规定下面列出的 ${remaining.length} 个组合记为“不适用”。有待审提议的组合不包括在内，请先审完它们。`,
      ),
    );
    const list = element("div", undefined, "relation-confirm-list");
    for (const pair of remaining)
      list.append(element("p", name(pair.interaction_ref)));
    const reasonLabel = element("label", "理由（可不填）");
    const reason = element("textarea");
    reason.rows = 2;
    reasonLabel.append(reason);
    const error = element("p", "", "error");
    const actions = element("div", undefined, "relation-confirm-actions");
    const confirm = button("收尾", async () => {
      actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        await close(
          authorizationRef,
          remaining.map((p) => p.interaction_ref),
          (reason.value.trim() || "审核者确认"),
        );
        dialog.close();
      } catch (e) {
        error.textContent = e.message;
      } finally {
        actions.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
    }, "primary");
    actions.append(confirm, button("Cancel", () => dialog.close()));
    dialog.append(list, reasonLabel, error, actions);
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  }
  // One dialog for every declaration's remaining pairs. The server records one
  // closure per declaration, so the closures are sent one after another.
  function confirmCloseAll() {
    const plan = page.packet.evidence.authorizations
      .map((a) => [a.revision_ref, openPairs(a.revision_ref).map((p) => p.interaction_ref)])
      .filter(([, refs]) => refs.length);
    if (!plan.length) return;
    const total = plan.reduce((n, [, refs]) => n + refs.length, 0);
    const dialog = element("dialog", undefined, "relation-confirm");
    dialog.append(
      element("h2", `全部收尾（${total} 个组合）`),
      element(
        "p",
        `下面每条规定剩下的组合（没有判断、也没有待审提议的）都记为“不适用”。有待审提议的不包括在内。按规定逐条写入，共 ${plan.length} 条。`,
      ),
    );
    const list = element("div", undefined, "relation-confirm-list");
    for (const [ref, refs] of plan)
      list.append(element("p", `${short(name(ref))} · ${refs.length} 个动作`));
    const reasonLabel = element("label", "理由（可不填）");
    const reason = element("textarea");
    reason.rows = 2;
    reasonLabel.append(reason);
    const error = element("p", "", "error");
    const actions = element("div", undefined, "relation-confirm-actions");
    const go = button("全部收尾", async () => {
      actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
      let done = 0;
      try {
        for (const [ref, refs] of plan) {
          error.textContent = `正在写入 ${done + 1} / ${plan.length}…`;
          await close(ref, refs, (reason.value.trim() || "审核者确认"));
          done += 1;
        }
        dialog.close();
      } catch (e) {
        error.textContent = `已写入 ${done} / ${plan.length}，中途停止：${e.message}`;
      } finally {
        actions.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
    }, "primary");
    actions.append(go, button("Cancel", () => dialog.close()));
    dialog.append(list, reasonLabel, error, actions);
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  }
  function confirmBatch() {
    const chosen = [...selected].map((id) => records.get(id));
    if (!chosen.length) return;
    const dialog = element("dialog", undefined, "relation-confirm");
    dialog.append(
      element("h2", `批量处理 ${chosen.length} 条`),
      element(
        "p",
        "下面列出全部勾选的条目（包括当前筛选之外的）。",
      ),
    );
    const list = element("div", undefined, "relation-confirm-list");
    for (const row of chosen) {
      const c = row.content;
      list.append(
        element(
          "p",
          `${name(c.authorization_ref)} → ${name(c.interaction_ref)} · ${words[c.applicability]} · ${scope(row) || "整个动作"}`,
        ),
      );
    }
    const reasonLabel = element(
      "label",
      "理由（可不填，所有条目共用）",
    );
    const reason = element("textarea");
    reason.rows = 2;
    reasonLabel.append(reason);
    const error = element("p", "", "error");
    const actions = element("div", undefined, "relation-confirm-actions");
    for (const [value, title] of [
      ["accept", "全部接受"],
      ["reject", "全部拒绝"],
      ["reject-not-applicable", "全部拒绝（不适用）"],
      ["defer", "全部暂缓"],
    ]) {
      const action = button(title, async () => {
        actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
        try {
          await submit([...selected], value, (reason.value.trim() || "审核者确认"));
          dialog.close();
        } catch (e) {
          error.textContent = e.message;
        } finally {
          actions
            .querySelectorAll("button")
            .forEach((b) => (b.disabled = false));
        }
      });
      actions.append(action);
    }
    actions.append(button("Cancel", () => dialog.close()));
    dialog.append(list, reasonLabel, error, actions);
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  }
  return {
    load(next) {
      page = next;
      selected.clear();
      focus = null;
      records = new Map(
        page.packet.view.revisions.map((r) => [r.revision_id, r]),
      );
      pairs = page.packet.view.worklist;
      outstanding = new Set(pairs.flatMap((p) => p.outstanding_revision_refs));
      endpoints = new Map();
      for (const [key, prefix] of [
        ["authorizations", "A"],
        ["interactions", "I"],
      ])
        page.packet.evidence[key].forEach((e, i) =>
          endpoints.set(e.revision_ref, {
            name: `${e.content.local_id || prefix + (i + 1)} · ${label(e.content)}`,
          }),
        );
      render();
    },
  };
}
