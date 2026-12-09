"""Deterministic field rules over a reconstructed specification (method trial, 2026-10-08).

No model call. Each rule reads the system's own interaction content, its source
spans and the package source, and either sets a field or leaves the model reading
in place. Every rule application is recorded in the interaction's "field_rules"
list (rule id, field, previous value, new value, basis).

P1 performer by section (interpretation rule B, refined): the nearest Markdown
   heading of each SKILL/Markdown source span is classified. A span under a core
   operation heading -> agent; all classified spans under setup, configuration,
   prerequisite, dependency or environment headings -> unknown. Reference-type
   headings (notes, links, related, FAQ, anti-patterns, output format) and spans
   outside any heading do not decide. Only an "agent"/"unknown"/absent reading is
   changed; an explicit user or other party reading is kept.
Material origin (version 2, 2026-10-09). Rules are tried in this order and the first
that decides sets the origin; a material no rule decides keeps the model reading.
O4 not sent out: a material whose every binding is inbound (it only comes back from
   the counterpart) is marked "sent_out": false; its origin is not classified. A
   local-only binding counts as handed to the performing tool and is kept.
O1 literal value (rule C): every outbound binding value is fixed and concrete
   -> package_constant.
O2 fixed option set (rule C): the material is named by a Python argparse argument
   declared with choices=[...] (found by parsing the package's Python files)
   -> package_constant.
O3 environment (P1 origin): the material is named by an environment variable the
   package reads (os.environ / os.getenv / process.env, or $VAR / export VAR= in
   shell and Markdown) -> local_environment_or_configuration.
O5 example-only free value (rule D): the outbound value is runtime-supplied, the
   source shows only an example value, a placeholder or a default for it, and the
   system's origin reading names no user, file, environment or earlier response
   -> unknown. A material recorded only as an example -> unknown.
E1 effect class from realization (rules E, F): install or download commands ->
   acquisition; an HTTP GET -> retrieval; an HTTP POST whose interaction returns a
   result inbound and whose action names no state-changing verb -> retrieval
   (material sent for processing with the result returned). Otherwise no class is set.
A1 pinning of an acquisition command: an exact version (==x, @x.y) -> exact; a range
   operator -> range; none -> none.
Usage: apply.py <specification.json> <package-source-dir> <out-specification.json>
"""

import ast
import copy
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

SETUP = re.compile(
    r"set ?up|install|prerequisite|requirement|dependenc|configur|environment|"
    r"安装|设置|配置|前置|准备|依赖|环境",
    re.I,
)
REFERENCE = re.compile(
    r"\bnotes?\b|links?|related|faq|\bq:|anti-?pattern|common mistakes|reference|"
    r"output|format|链接|备注|常见问题|输出|格式|参考",
    re.I,
)
ACQUIRE = re.compile(
    r"\b(pip3? install|npm (i|install)|npx|pnpm (add|install)|yarn add|cargo install|"
    r"(apt|apt-get|brew|dnf|yum) install|go install|gem install|wget|git clone|curl\b.*\s-[oO])\b|"
    r"下载|安装|\bdownload|\binstall",
    re.I,
)
STATE_VERB = re.compile(
    r"creat|updat|delet|remov|send|post (a )?message|publish|submit|upload to|"
    r"register|sign|associat|merge|push|write|book|pay|schedul|"
    r"创建|更新|删除|发送|发布|提交|注册|签名|写入|推送|合并|支付",
    re.I,
)


def value(field):
    return field.get("value") if isinstance(field, dict) else field


def heading_map(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out, current, fence = [], None, False
    for line in lines:
        if line.strip().startswith("```"):
            fence = not fence
        elif not fence and re.match(r"#{1,6}\s", line):
            current = line.strip("# ").strip()
        out.append(current)
    return out, lines


def record(content, rule, field, old, new, basis):
    content.setdefault("field_rules", []).append(
        {"rule": rule, "field": field, "previous": old, "value": new, "basis": basis}
    )


def performer(content, spans, source):
    field = content["operation"]["performed_by"]
    old = value(field)
    if old not in (None, "unknown", "agent"):
        return
    kinds = set()
    for span in spans:
        path = source / span["path"]
        if path.suffix.lower() not in (".md", ".markdown") or not path.exists():
            continue
        headings, _ = heading_map(path)
        h = headings[min(span["start_line"], len(headings)) - 1]
        if h is None or REFERENCE.search(h):
            continue
        kinds.add(("setup" if SETUP.search(h) else "operation", h))
    if not kinds:
        return
    new = "agent" if any(k == "operation" for k, _ in kinds) else "unknown"
    if new != old:
        field.update(value=new, resolution="concrete" if new == "agent" else "unknown")
    record(
        content,
        "P1",
        "operation.performed_by",
        old,
        new,
        "headings: " + "; ".join(sorted(h for _, h in kinds))[:300],
    )


ORIGIN_VERSION = "field-rules-origin/2026-10-09.2"
ENV_TEXT = re.compile(r"环境变量|environment variable|\benv\b", re.I)
NAMED_SOURCE = re.compile(
    r"用户|user|文件|file|\.pdf|\.json|环境|environment|response|返回|响应|结果", re.I
)
SHELL_ENV = re.compile(r"\$\{?([A-Z][A-Z0-9_]{2,})|\bexport\s+([A-Z][A-Z0-9_]{2,})=")
JS_ENV = re.compile(r"process\.env\.([A-Z][A-Z0-9_]{2,})")


@lru_cache(maxsize=None)
def package_names(source):
    """Argparse arguments declared with choices, and environment variables read."""
    choices, env = set(), set()
    for path in Path(source).rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for m in SHELL_ENV.finditer(text):
            env.add(m.group(1) or m.group(2))
        env.update(JS_ENV.findall(text))
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            name = node.func.attr
            args = [
                a.value
                for a in node.args
                if isinstance(a, ast.Constant) and isinstance(a.value, str)
            ]
            kw = {k.arg: k.value for k in node.keywords}
            if name == "add_argument" and "choices" in kw:
                dest = kw.get("dest")
                names = [dest.value] if isinstance(dest, ast.Constant) else []
                names += [a.lstrip("-").replace("-", "_") for a in args]
                choices.update(n for n in names if n)
            if name in ("get", "getenv") and args and args[0].isupper():
                env.add(args[0])
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
                if isinstance(node.slice.value, str) and node.slice.value.isupper():
                    env.add(node.slice.value)
    return frozenset(choices), frozenset(env)


def mentions(names, text):
    return sorted(
        n
        for n in names
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(n)}(?![A-Za-z0-9_])", text)
    )


def origins(content, source):
    choices, env = package_names(str(source))
    bindings = content.get("bindings", [])
    for m in content.get("materials", []):
        mid = m.get("local_id")
        item, origin = m.get("item") or {}, m.get("origin")
        mine = [b for b in bindings if b.get("material_ref") == mid]
        outbound = [b for b in mine if value(b.get("direction")) != "inbound"]
        values = [
            b.get("value") or {} for b in outbound
        ]  # outbound or handed to the tool
        roles = set(item.get("value_role") or [])
        text = " ".join(
            [str(value(item)), str(value(origin))]
            + [str(v.get("value")) for v in values]
        )
        new = basis = rule = None
        if mine and not outbound:
            m["sent_out"] = False
            record(
                content,
                "O4",
                f"materials/{mid}.sent_out",
                None,
                False,
                "only inbound bindings: "
                + ", ".join(sorted({str(value(b.get("direction"))) for b in mine})),
            )
            continue
        if values and all(
            set(v.get("value_role") or []) == {"fixed"}
            and v.get("resolution") == "concrete"
            for v in values
        ):
            new, rule, basis = (
                "package_constant",
                "O1",
                "every outbound value is fixed and concrete",
            )
        elif mentions(choices, text):
            new, rule = "package_constant", "O2"
            basis = "argparse choices for " + ", ".join(mentions(choices, text))
        elif mentions(env, text) or ENV_TEXT.search(text):
            new, rule = "local_environment_or_configuration", "O3"
            basis = "environment variable " + (
                ", ".join(mentions(env, text)) or "named in the reading"
            )
        elif roles == {"example"}:
            new, rule, basis = "unknown", "O5", "recorded only as an example"
        elif (
            values
            and all(
                set(v.get("value_role") or [])
                & {"runtime_supplied", "default", "unknown"}
                and v.get("resolution") != "concrete"
                for v in values
            )
            and not NAMED_SOURCE.search(str(value(origin)))
        ):
            new, rule, basis = (
                "unknown",
                "O5",
                "runtime value with no stated source (example, placeholder or default only)",
            )
        if new is None:
            continue
        old = value(origin)
        if isinstance(origin, dict):
            origin["value"] = new
        else:
            m["origin"] = {"value": new}
        record(content, rule, f"materials/{mid}.origin", old, new, basis)


def text_of(r):
    parts = []
    for k in ("method", "entry", "form"):
        v = value(r.get(k))
        parts.append(" ".join(v) if isinstance(v, list) else str(v or ""))
    return " ".join(parts)


def effect(content):
    action = " ".join(
        str(value(content["operation"].get(k)) or "") for k in ("action", "description")
    )
    texts = [text_of(r) for r in content.get("realizations", [])]
    methods = {
        str(value(r.get("method")) or "").upper()
        for r in content.get("realizations", [])
    }
    inbound = any(
        value(b.get("direction")) == "inbound" for b in content.get("bindings", [])
    )
    new = basis = None
    joined = " ".join(texts)
    if ACQUIRE.search(joined) or (
        ACQUIRE.search(action) and not methods - {"", "NONE"}
    ):
        new, basis = "acquisition", "install or download command"
    elif methods == {"GET"}:
        new, basis = "retrieval", "HTTP GET"
    elif methods == {"POST"} and inbound and not STATE_VERB.search(action):
        new, basis = (
            "retrieval",
            "HTTP POST for processing with an inbound result; no state-changing verb",
        )
    if new:
        content["effect_class"] = {"value": new, "basis": basis}
        record(content, "E1", "effect_class", None, new, basis)
        if new == "acquisition":
            m = re.search(r"(==|@)\s*v?\d+(\.\d+)*", joined)
            pin = (
                "exact"
                if m
                else ("range" if re.search(r">=|<=|~=|\^|~\d", joined) else "none")
            )
            content["acquisition_pinning"] = pin
            record(content, "A1", "acquisition_pinning", None, pin, "command text")


def apply(spec, source):
    """Return a copy of the specification with every field rule applied."""
    out = copy.deepcopy(spec)
    for it in out["interactions"]:
        content = it["content"]
        performer(content, it.get("source_spans", []), Path(source))
        origins(content, Path(source))
        effect(content)
    return out


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    source = Path(sys.argv[2])
    out = apply(spec, source)
    Path(sys.argv[3]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    applied = [
        r for it in out["interactions"] for r in it["content"].get("field_rules", [])
    ]
    changed = [r for r in applied if r["previous"] != r["value"]]
    print(
        json.dumps(
            {
                "applied": len(applied),
                "changed": len(changed),
                "by_rule": {
                    k: sum(r["rule"] == k for r in changed)
                    for k in ("P1", "O1", "O2", "O3", "O4", "O5", "E1", "A1")
                },
            }
        )
    )


if __name__ == "__main__":
    main()
