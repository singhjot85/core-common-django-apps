/**
 * Guided condition/value expression builder with lossless raw JSON fallback
 * for custom or unrecognized expression AST shapes.
 */

import { clear, deepClone, el } from "./state.js";

const COMPARE_OPS = ["eq", "ne", "lt", "lte", "gt", "gte", "in", "not_in", "contains"];
const ARITH_OPS = ["add", "sub", "mul", "div", "mod"];

function detectNodeKind(expr) {
    if (expr === null || typeof expr !== "object" || Array.isArray(expr)) {
        return "literal";
    }
    if (Object.prototype.hasOwnProperty.call(expr, "path")) return "path";
    if (Object.prototype.hasOwnProperty.call(expr, "literal")) return "literal_obj";
    if (Object.prototype.hasOwnProperty.call(expr, "all")) return "all";
    if (Object.prototype.hasOwnProperty.call(expr, "any")) return "any";
    if (Object.prototype.hasOwnProperty.call(expr, "not")) return "not";
    if (Object.prototype.hasOwnProperty.call(expr, "fn")) return "fn";
    if (Object.prototype.hasOwnProperty.call(expr, "op")) return "op";
    return "raw";
}

function defaultNodeForKind(kind) {
    switch (kind) {
        case "path":
            return { path: "input." };
        case "literal_obj":
            return { literal: "" };
        case "all":
            return { all: [{ op: "eq", left: { path: "input." }, right: "" }] };
        case "any":
            return { any: [{ op: "eq", left: { path: "input." }, right: "" }] };
        case "not":
            return { not: { op: "eq", left: { path: "input." }, right: "" } };
        case "fn":
            return { fn: "len", args: [{ path: "input." }] };
        case "op":
            return { op: "eq", left: { path: "input." }, right: "" };
        case "raw":
            return {};
        default:
            return "";
    }
}

export function renderExpressionEditor(container, { value, readOnly, knownPaths, functions, onChange, label = "Expression" }) {
    clear(container);
    const kind = detectNodeKind(value);
    const pathListId = `re-paths-${Math.random().toString(36).slice(2, 8)}`;

    const datalist = el("datalist", { id: pathListId });
    for (const p of knownPaths || []) {
        datalist.appendChild(el("option", { value: p }));
    }

    const header = el(
        "div",
        { className: "re-subcard-head" },
        el("span", { className: "re-muted", textContent: label }),
        el(
            "select",
            {
                disabled: readOnly,
                "aria-label": `${label} type`,
                style: "width:auto;min-width:130px;",
                onchange(evt) {
                    onChange(defaultNodeForKind(evt.target.value));
                },
            },
            el("option", { value: "op", selected: kind === "op", textContent: "Comparison / Op" }),
            el("option", { value: "all", selected: kind === "all", textContent: "AND (all)" }),
            el("option", { value: "any", selected: kind === "any", textContent: "OR (any)" }),
            el("option", { value: "not", selected: kind === "not", textContent: "NOT" }),
            el("option", { value: "path", selected: kind === "path", textContent: "Path ref" }),
            el("option", { value: "fn", selected: kind === "fn", textContent: "Function call" }),
            el("option", { value: "literal", selected: kind === "literal", textContent: "Literal value" }),
            el("option", { value: "literal_obj", selected: kind === "literal_obj", textContent: "Wrapped literal" }),
            el("option", { value: "raw", selected: kind === "raw", textContent: "Raw JSON (lossless)" })
        )
    );

    const wrap = el("div", { className: "re-subcard" }, header, datalist);

    if (kind === "path") {
        wrap.appendChild(
            el("input", {
                type: "text",
                className: "re-mono",
                list: pathListId,
                readOnly,
                value: value.path || "",
                placeholder: "input.field",
                onchange(evt) {
                    const next = deepClone(value);
                    next.path = evt.target.value;
                    onChange(next);
                },
            })
        );
    } else if (kind === "op") {
        const allOps = [...COMPARE_OPS, ...ARITH_OPS];
        const opSelect = el(
            "select",
            {
                disabled: readOnly,
                onchange(evt) {
                    const next = deepClone(value);
                    next.op = evt.target.value;
                    onChange(next);
                },
            },
            ...allOps.map((op) => el("option", { value: op, selected: value.op === op, textContent: op }))
        );
        if (value.op && !allOps.includes(value.op)) {
            opSelect.appendChild(el("option", { value: value.op, selected: true, textContent: `${value.op} (custom)` }));
        }
        const leftBox = el("div");
        const rightBox = el("div");
        wrap.appendChild(
            el("div", { className: "re-field" }, el("label", { textContent: "Operator" }), opSelect),
            el("div", { className: "re-expr-group" }, leftBox, rightBox)
        );
        renderExpressionEditor(leftBox, {
            value: value.left !== undefined ? value.left : "",
            readOnly,
            knownPaths,
            functions,
            label: "Left operand",
            onChange(nextLeft) {
                const next = deepClone(value);
                next.left = nextLeft;
                onChange(next);
            },
        });
        renderExpressionEditor(rightBox, {
            value: value.right !== undefined ? value.right : "",
            readOnly,
            knownPaths,
            functions,
            label: "Right operand",
            onChange(nextRight) {
                const next = deepClone(value);
                next.right = nextRight;
                onChange(next);
            },
        });
    } else if (kind === "all" || kind === "any") {
        const items = Array.isArray(value[kind]) ? value[kind] : [];
        const group = el("div", { className: "re-expr-group" });
        items.forEach((child, idx) => {
            const itemWrap = el("div");
            renderExpressionEditor(itemWrap, {
                value: child,
                readOnly,
                knownPaths,
                functions,
                label: `${kind.toUpperCase()} #${idx + 1}`,
                onChange(nextChild) {
                    const next = deepClone(value);
                    next[kind][idx] = nextChild;
                    onChange(next);
                },
            });
            if (!readOnly && items.length > 1) {
                itemWrap.appendChild(
                    el("button", {
                        type: "button",
                        className: "re-btn re-btn-sm re-btn-danger",
                        textContent: "Remove clause",
                        onclick() {
                            const next = deepClone(value);
                            next[kind].splice(idx, 1);
                            onChange(next);
                        },
                    })
                );
            }
            group.appendChild(itemWrap);
        });
        if (!readOnly) {
            group.appendChild(
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-sm",
                    textContent: "+ Add clause",
                    onclick() {
                        const next = deepClone(value);
                        next[kind].push({ op: "eq", left: { path: "input." }, right: "" });
                        onChange(next);
                    },
                })
            );
        }
        wrap.appendChild(group);
    } else if (kind === "not") {
        const inner = el("div", { className: "re-expr-group" });
        renderExpressionEditor(inner, {
            value: value.not,
            readOnly,
            knownPaths,
            functions,
            label: "Negated expression",
            onChange(nextInner) {
                const next = deepClone(value);
                next.not = nextInner;
                onChange(next);
            },
        });
        wrap.appendChild(inner);
    } else if (kind === "fn") {
        const fnIds = (functions || []).map((f) => f.id);
        const fnSelect = el(
            "select",
            {
                disabled: readOnly,
                onchange(evt) {
                    const next = deepClone(value);
                    next.fn = evt.target.value;
                    onChange(next);
                },
            },
            ...fnIds.map((id) => el("option", { value: id, selected: value.fn === id, textContent: id }))
        );
        if (value.fn && !fnIds.includes(value.fn)) {
            fnSelect.appendChild(el("option", { value: value.fn, selected: true, textContent: `${value.fn} (custom)` }));
        }
        const args = Array.isArray(value.args) ? value.args : [];
        const argsBox = el("div", { className: "re-expr-group" });
        args.forEach((arg, idx) => {
            const box = el("div");
            renderExpressionEditor(box, {
                value: arg,
                readOnly,
                knownPaths,
                functions,
                label: `Arg #${idx + 1}`,
                onChange(nextArg) {
                    const next = deepClone(value);
                    next.args[idx] = nextArg;
                    onChange(next);
                },
            });
            if (!readOnly) {
                box.appendChild(
                    el("button", {
                        type: "button",
                        className: "re-btn re-btn-sm re-btn-danger",
                        textContent: "Remove arg",
                        onclick() {
                            const next = deepClone(value);
                            next.args.splice(idx, 1);
                            onChange(next);
                        },
                    })
                );
            }
            argsBox.appendChild(box);
        });
        wrap.appendChild(
            el("div", { className: "re-field" }, el("label", { textContent: "Function" }), fnSelect),
            argsBox
        );
        if (!readOnly) {
            wrap.appendChild(
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-sm",
                    textContent: "+ Add argument",
                    onclick() {
                        const next = deepClone(value);
                        if (!Array.isArray(next.args)) next.args = [];
                        next.args.push("");
                        onChange(next);
                    },
                })
            );
        }
    } else if (kind === "literal" || kind === "literal_obj") {
        const innerVal = kind === "literal_obj" ? value.literal : value;
        const jsonText = JSON.stringify(innerVal === undefined ? null : innerVal);
        const errText = el("div", { className: "re-muted" });
        wrap.appendChild(
            el("input", {
                type: "text",
                className: "re-mono",
                readOnly,
                value: jsonText,
                placeholder: 'JSON literal e.g. "gold", 42, true, null',
                onchange(evt) {
                    try {
                        const parsed = JSON.parse(evt.target.value);
                        errText.textContent = "";
                        if (kind === "literal_obj") {
                            const next = deepClone(value);
                            next.literal = parsed;
                            onChange(next);
                        } else {
                            onChange(parsed);
                        }
                    } catch (err) {
                        errText.textContent = `Invalid JSON literal: ${err.message}`;
                    }
                },
            }),
            errText
        );
    } else {
        const errText = el("div", { className: "re-muted" });
        wrap.appendChild(
            el("textarea", {
                className: "re-code-area",
                readOnly,
                value: JSON.stringify(value, null, 2),
                onchange(evt) {
                    try {
                        const parsed = JSON.parse(evt.target.value);
                        errText.textContent = "";
                        onChange(parsed);
                    } catch (err) {
                        errText.textContent = `Invalid JSON: ${err.message}`;
                    }
                },
            }),
            errText
        );
    }

    container.appendChild(wrap);
}
