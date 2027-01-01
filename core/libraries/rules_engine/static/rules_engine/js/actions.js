/**
 * Registry-driven action and policy builder preserving unknown keys losslessly.
 */

import { renderExpressionEditor } from "./expressions.js";
import { clear, deepClone, el } from "./state.js";

export function renderPolicySelect(labelText, value, optionsList, { readOnly, onChange }) {
    const items = optionsList || [];
    const select = el(
        "select",
        {
            disabled: readOnly,
            onchange(evt) {
                onChange(evt.target.value || undefined);
            },
        },
        el("option", { value: "", selected: !value, textContent: "(default)" }),
        ...items.map((opt) =>
            el("option", {
                value: opt.id,
                selected: value === opt.id,
                textContent: opt.label ? `${opt.label} (${opt.id})` : opt.id,
            })
        )
    );
    if (value && !items.some((item) => item.id === value)) {
        select.appendChild(el("option", { value, selected: true, textContent: `${value} (custom)` }));
    }
    return el("div", { className: "re-field" }, el("label", { textContent: labelText }), select);
}

export function renderActionsEditor(container, { actions, actionDefs, functions, knownPaths, readOnly, onChange }) {
    clear(container);
    const list = Array.isArray(actions) ? actions : [];
    const defs = Array.isArray(actionDefs) ? actionDefs : [];
    const pathListId = `re-act-paths-${Math.random().toString(36).slice(2, 8)}`;
    const datalist = el("datalist", { id: pathListId });
    for (const p of knownPaths || []) {
        datalist.appendChild(el("option", { value: p }));
    }
    container.appendChild(datalist);

    list.forEach((action, idx) => {
        const currentType = action && action.type ? action.type : "set";
        const typeSelect = el(
            "select",
            {
                disabled: readOnly,
                onchange(evt) {
                    const next = deepClone(list);
                    next[idx] = { ...next[idx], type: evt.target.value };
                    onChange(next);
                },
            },
            ...defs.map((def) =>
                el("option", {
                    value: def.id,
                    selected: currentType === def.id,
                    textContent: def.label ? `${def.label} (${def.id})` : def.id,
                })
            )
        );
        if (currentType && !defs.some((d) => d.id === currentType)) {
            typeSelect.appendChild(
                el("option", { value: currentType, selected: true, textContent: `${currentType} (custom)` })
            );
        }

        const card = el(
            "div",
            { className: "re-subcard" },
            el(
                "div",
                { className: "re-subcard-head" },
                el("strong", { textContent: `Action #${idx + 1}` }),
                readOnly
                    ? null
                    : el("button", {
                          type: "button",
                          className: "re-btn re-btn-sm re-btn-danger",
                          textContent: "Remove",
                          onclick() {
                              const next = deepClone(list);
                              next.splice(idx, 1);
                              onChange(next);
                          },
                      })
            ),
            el(
                "div",
                { className: "re-row" },
                el("div", { className: "re-field" }, el("label", { textContent: "Type" }), typeSelect),
                el(
                    "div",
                    { className: "re-field" },
                    el("label", { textContent: "Target path" }),
                    el("input", {
                        type: "text",
                        className: "re-mono",
                        list: pathListId,
                        readOnly,
                        value: action && action.target !== undefined ? action.target : "",
                        placeholder: "output.result",
                        onchange(evt) {
                            const next = deepClone(list);
                            if (evt.target.value) {
                                next[idx].target = evt.target.value;
                            } else {
                                delete next[idx].target;
                            }
                            onChange(next);
                        },
                    })
                )
            )
        );

        const valueHost = el("div");
        renderExpressionEditor(valueHost, {
            value: action && action.value !== undefined ? action.value : "",
            readOnly,
            knownPaths,
            functions,
            label: "Value / Expression",
            onChange(nextVal) {
                const next = deepClone(list);
                next[idx].value = nextVal;
                onChange(next);
            },
        });
        card.appendChild(valueHost);

        if (currentType === "raise") {
            card.appendChild(
                el(
                    "div",
                    { className: "re-field" },
                    el("label", { textContent: "Error message" }),
                    el("input", {
                        type: "text",
                        readOnly,
                        value: action.message || "",
                        onchange(evt) {
                            const next = deepClone(list);
                            next[idx].message = evt.target.value;
                            onChange(next);
                        },
                    })
                )
            );
        }

        container.appendChild(card);
    });

    if (!readOnly) {
        container.appendChild(
            el("button", {
                type: "button",
                className: "re-btn re-btn-sm",
                textContent: "+ Add action",
                onclick() {
                    const next = deepClone(list);
                    next.push({ type: "set", target: "output.", value: "" });
                    onChange(next);
                },
            })
        );
    }
}
