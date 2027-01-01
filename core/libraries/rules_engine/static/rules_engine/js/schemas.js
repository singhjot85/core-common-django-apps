/**
 * Structured input/output schema editor, static config editor, and explicit
 * defaults editor with lossless unknown-keyword preservation.
 */

import { clear, deepClone, el } from "./state.js";

const SCHEMA_TYPES = ["string", "number", "integer", "boolean", "object", "array", "null"];

function renderSchemaSection(title, schema, { readOnly, onChange }) {
    const current = schema && typeof schema === "object" ? deepClone(schema) : { type: "object", properties: {} };
    const props = current.properties && typeof current.properties === "object" ? current.properties : {};
    const required = new Set(Array.isArray(current.required) ? current.required : []);

    const card = el("div", { className: "re-card" });
    card.appendChild(
        el(
            "div",
            { className: "re-panel-head" },
            el("h2", { textContent: title }),
            readOnly
                ? null
                : el("button", {
                      type: "button",
                      className: "re-btn re-btn-sm",
                      textContent: "+ Field",
                      onclick() {
                          const next = deepClone(current);
                          if (!next.properties || typeof next.properties !== "object") {
                              next.properties = {};
                          }
                          let idx = Object.keys(next.properties).length + 1;
                          while (Object.prototype.hasOwnProperty.call(next.properties, `field_${idx}`)) {
                              idx += 1;
                          }
                          next.properties[`field_${idx}`] = { type: "string" };
                          onChange(next);
                      },
                  })
        )
    );

    const propNames = Object.keys(props);
    if (!propNames.length) {
        card.appendChild(el("div", { className: "re-empty", textContent: "No properties declared." }));
    } else {
        const table = el(
            "table",
            { className: "re-table" },
            el(
                "thead",
                {},
                el(
                    "tr",
                    {},
                    el("th", { textContent: "Property" }),
                    el("th", { textContent: "Type" }),
                    el("th", { textContent: "Req" }),
                    el("th", { textContent: "Default (JSON)" }),
                    el("th", { textContent: "" })
                )
            )
        );
        const tbody = el("tbody");
        for (const propName of propNames) {
            const propDef = props[propName] && typeof props[propName] === "object" ? props[propName] : { type: "string" };
            const currentType = typeof propDef.type === "string" ? propDef.type : "";
            const nameInput = el("input", {
                type: "text",
                className: "re-mono",
                readOnly,
                value: propName,
                onchange(evt) {
                    const renamed = evt.target.value.trim();
                    if (!renamed || renamed === propName || Object.prototype.hasOwnProperty.call(props, renamed)) {
                        evt.target.value = propName;
                        return;
                    }
                    const next = deepClone(current);
                    const rebuilt = {};
                    for (const [k, v] of Object.entries(next.properties)) {
                        rebuilt[k === propName ? renamed : k] = v;
                    }
                    next.properties = rebuilt;
                    if (Array.isArray(next.required)) {
                        next.required = next.required.map((r) => (r === propName ? renamed : r));
                    }
                    onChange(next);
                },
            });
            const typeSelect = el(
                "select",
                {
                    disabled: readOnly,
                    onchange(evt) {
                        const next = deepClone(current);
                        if (evt.target.value) {
                            next.properties[propName] = { ...next.properties[propName], type: evt.target.value };
                        } else {
                            delete next.properties[propName].type;
                        }
                        onChange(next);
                    },
                },
                el("option", { value: "", selected: !currentType, textContent: "(any)" }),
                ...SCHEMA_TYPES.map((t) =>
                    el("option", { value: t, selected: currentType === t, textContent: t })
                )
            );
            const reqBox = el("input", {
                type: "checkbox",
                checked: required.has(propName),
                disabled: readOnly,
                onchange(evt) {
                    const next = deepClone(current);
                    const reqSet = new Set(Array.isArray(next.required) ? next.required : []);
                    if (evt.target.checked) {
                        reqSet.add(propName);
                    } else {
                        reqSet.delete(propName);
                    }
                    if (reqSet.size) {
                        next.required = Array.from(reqSet);
                    } else {
                        delete next.required;
                    }
                    onChange(next);
                },
            });
            const hasDefault = Object.prototype.hasOwnProperty.call(propDef, "default");
            const defaultInput = el("input", {
                type: "text",
                className: "re-mono",
                readOnly,
                placeholder: "(omitted)",
                value: hasDefault ? JSON.stringify(propDef.default) : "",
                onchange(evt) {
                    const next = deepClone(current);
                    const raw = evt.target.value.trim();
                    if (!raw) {
                        delete next.properties[propName].default;
                        onChange(next);
                        return;
                    }
                    try {
                        next.properties[propName].default = JSON.parse(raw);
                        onChange(next);
                    } catch {
                        evt.target.focus();
                    }
                },
            });
            const removeBtn = readOnly
                ? null
                : el("button", {
                      type: "button",
                      className: "re-btn re-btn-sm re-btn-danger",
                      textContent: "×",
                      "aria-label": `Remove ${propName}`,
                      onclick() {
                          const next = deepClone(current);
                          delete next.properties[propName];
                          if (Array.isArray(next.required)) {
                              next.required = next.required.filter((r) => r !== propName);
                              if (!next.required.length) delete next.required;
                          }
                          onChange(next);
                      },
                  });
            tbody.appendChild(
                el(
                    "tr",
                    {},
                    el("td", {}, nameInput),
                    el("td", {}, typeSelect),
                    el("td", {}, reqBox),
                    el("td", {}, defaultInput),
                    el("td", {}, removeBtn)
                )
            );
        }
        table.appendChild(tbody);
        card.appendChild(table);
    }

    const rawErr = el("div", { className: "re-muted" });
    card.appendChild(
        el(
            "details",
            { style: "margin-top:10px;" },
            el("summary", { className: "re-muted", textContent: "Raw JSON Schema (preserves all keywords)" }),
            el("textarea", {
                className: "re-code-area",
                readOnly,
                value: JSON.stringify(current, null, 2),
                onchange(evt) {
                    try {
                        const parsed = JSON.parse(evt.target.value);
                        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                            throw new Error("Schema must be a JSON object.");
                        }
                        rawErr.textContent = "";
                        onChange(parsed);
                    } catch (err) {
                        rawErr.textContent = `Invalid JSON: ${err.message}`;
                    }
                },
            }),
            rawErr
        )
    );
    return card;
}

function renderKeyValueCard(title, obj, { readOnly, onChange, helpText }) {
    const current = obj && typeof obj === "object" ? deepClone(obj) : {};
    const card = el("div", { className: "re-card" });
    card.appendChild(
        el(
            "div",
            { className: "re-panel-head" },
            el("h2", { textContent: title }),
            readOnly
                ? null
                : el("button", {
                      type: "button",
                      className: "re-btn re-btn-sm",
                      textContent: "+ Key",
                      onclick() {
                          const next = deepClone(current);
                          let idx = Object.keys(next).length + 1;
                          while (Object.prototype.hasOwnProperty.call(next, `key_${idx}`)) {
                              idx += 1;
                          }
                          next[`key_${idx}`] = null;
                          onChange(next);
                      },
                  })
        )
    );
    if (helpText) {
        card.appendChild(el("p", { className: "re-muted", style: "margin-top:0;", textContent: helpText }));
    }
    const keys = Object.keys(current);
    if (!keys.length) {
        card.appendChild(el("div", { className: "re-empty", textContent: "No entries configured." }));
    } else {
        for (const key of keys) {
            card.appendChild(
                el(
                    "div",
                    { className: "re-row", style: "margin-bottom:6px;" },
                    el("input", {
                        type: "text",
                        className: "re-mono",
                        readOnly,
                        value: key,
                        onchange(evt) {
                            const renamed = evt.target.value.trim();
                            if (!renamed || renamed === key || Object.prototype.hasOwnProperty.call(current, renamed)) {
                                evt.target.value = key;
                                return;
                            }
                            const next = {};
                            for (const [k, v] of Object.entries(current)) {
                                next[k === key ? renamed : k] = v;
                            }
                            onChange(next);
                        },
                    }),
                    el("input", {
                        type: "text",
                        className: "re-mono",
                        readOnly,
                        value: JSON.stringify(current[key]),
                        onchange(evt) {
                            try {
                                const next = deepClone(current);
                                next[key] = JSON.parse(evt.target.value);
                                onChange(next);
                            } catch {
                                evt.target.focus();
                            }
                        },
                    }),
                    readOnly
                        ? null
                        : el("button", {
                              type: "button",
                              className: "re-btn re-btn-sm re-btn-danger",
                              style: "flex:0 0 auto;",
                              textContent: "×",
                              onclick() {
                                  const next = deepClone(current);
                                  delete next[key];
                                  onChange(next);
                              },
                          })
                )
            );
        }
    }
    return card;
}

export function renderSchemasTab(container, { working, readOnly, onChange }) {
    clear(container);
    const grid = el("div", { className: "re-split-grid" });
    grid.appendChild(
        renderSchemaSection("Input Schema (Draft 2020-12)", working.input_schema, {
            readOnly,
            onChange(nextSchema) {
                working.input_schema = nextSchema;
                onChange();
            },
        })
    );
    grid.appendChild(
        renderSchemaSection("Output Schema (Draft 2020-12)", working.output_schema, {
            readOnly,
            onChange(nextSchema) {
                working.output_schema = nextSchema;
                onChange();
            },
        })
    );
    container.appendChild(grid);

    const lower = el("div", { className: "re-split-grid", style: "margin-top:12px;" });
    lower.appendChild(
        renderKeyValueCard("Static Config (config.*)", working.context, {
            readOnly,
            helpText: "Read-only configuration injected at execution time.",
            onChange(nextCtx) {
                working.context = nextCtx;
                onChange();
            },
        })
    );
    const defaultsObj = working.rule && typeof working.rule.defaults === "object" && working.rule.defaults !== null
        ? working.rule.defaults
        : {};
    lower.appendChild(
        renderKeyValueCard("Rule Defaults (rule.defaults)", defaultsObj, {
            readOnly,
            helpText: "Explicit initial defaults preserved verbatim on save (distinguishes null vs omitted).",
            onChange(nextDefaults) {
                if (Object.keys(nextDefaults).length) {
                    working.rule.defaults = nextDefaults;
                } else {
                    delete working.rule.defaults;
                }
                onChange();
            },
        })
    );
    container.appendChild(lower);

    const fullErr = el("div", { className: "re-muted" });
    container.appendChild(
        el(
            "div",
            { className: "re-card", style: "margin-top:12px;" },
            el("div", { className: "re-panel-head" }, el("h2", { textContent: "Canonical Rule DSL (JSON)" })),
            el("textarea", {
                className: "re-code-area",
                style: "min-height:240px;",
                readOnly,
                value: JSON.stringify(working.rule, null, 2),
                onchange(evt) {
                    try {
                        const parsed = JSON.parse(evt.target.value);
                        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                            throw new Error("Rule DSL must be a JSON object.");
                        }
                        fullErr.textContent = "";
                        working.rule = parsed;
                        onChange();
                    } catch (err) {
                        fullErr.textContent = `Invalid JSON: ${err.message}`;
                    }
                },
            }),
            fullErr
        )
    );
}
