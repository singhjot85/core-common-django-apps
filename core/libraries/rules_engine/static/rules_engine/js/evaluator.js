/**
 * Schema-driven dynamic input evaluator, dry-run runner, and structured output
 * / typed error renderer. Never displays partial rule_response on failure.
 */

import { clear, deepClone, el } from "./state.js";

function buildDefaultPayload(inputSchema) {
    const payload = {};
    const props = inputSchema && inputSchema.properties;
    if (!props || typeof props !== "object") {
        return payload;
    }
    for (const [key, def] of Object.entries(props)) {
        if (!def || typeof def !== "object") continue;
        if (Object.prototype.hasOwnProperty.call(def, "default")) {
            payload[key] = deepClone(def.default);
        } else if (def.type === "string") {
            payload[key] = "";
        } else if (def.type === "integer" || def.type === "number") {
            payload[key] = 0;
        } else if (def.type === "boolean") {
            payload[key] = false;
        } else if (def.type === "array") {
            payload[key] = [];
        } else if (def.type === "object") {
            payload[key] = {};
        } else {
            payload[key] = null;
        }
    }
    return payload;
}

export function createEvaluatorController({ onRunDryRun }) {
    let payloadState = null;
    let payloadSchemaKey = "";
    let useCandidate = true;
    let traceLevel = "debug";
    let lastError = null;
    let lastResult = null;

    function syncPayload(inputSchema) {
        const key = JSON.stringify(inputSchema || {});
        if (payloadState === null || key !== payloadSchemaKey) {
            if (payloadState === null) {
                payloadState = buildDefaultPayload(inputSchema);
            }
            payloadSchemaKey = key;
        }
    }

    return {
        setOutcome({ result = null, error = null }) {
            lastResult = result;
            lastError = error;
        },
        render(container, args) {
            const { working, activeRule, capabilities } = args;
            clear(container);
            syncPayload(working.input_schema);
            const canEval = Boolean(capabilities.evaluate_rule);
            const canDebug = Boolean(capabilities.debug_rule);
            if (!canDebug && traceLevel !== "off") {
                traceLevel = "off";
            }

            const rerender = () => this.render(container, args);

            const grid = el("div", { className: "re-split-grid" });
            const inputCard = el("div", { className: "re-card" });
            inputCard.appendChild(
                el(
                    "div",
                    { className: "re-panel-head" },
                    el("h2", { textContent: "Dry-Run Input" }),
                    el(
                        "div",
                        { className: "re-inline-actions" },
                        el("button", {
                            type: "button",
                            className: "re-btn re-btn-sm",
                            textContent: "Reset from schema",
                            onclick() {
                                payloadState = buildDefaultPayload(working.input_schema);
                                rerender();
                            },
                        })
                    )
                )
            );

            const props = (working.input_schema && working.input_schema.properties) || {};
            const propNames = Object.keys(props);
            const rawArea = el("textarea", {
                className: "re-code-area",
                style: "min-height:180px;",
                value: JSON.stringify(payloadState, null, 2),
                onchange(evt) {
                    try {
                        const parsed = JSON.parse(evt.target.value);
                        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                            throw new Error("Payload must be a JSON object.");
                        }
                        payloadState = parsed;
                        parseErr.textContent = "";
                    } catch (err) {
                        parseErr.textContent = `Invalid JSON: ${err.message}`;
                    }
                },
            });
            const parseErr = el("div", { className: "re-muted" });

            if (propNames.length) {
                for (const name of propNames) {
                    const def = props[name] || {};
                    const fieldWrap = el("div", { className: "re-field" }, el("label", { textContent: `${name}${def.type ? ` (${def.type})` : ""}` }));
                    if (def.type === "boolean") {
                        fieldWrap.appendChild(
                            el("input", {
                                type: "checkbox",
                                checked: Boolean(payloadState[name]),
                                onchange(evt) {
                                    payloadState[name] = evt.target.checked;
                                    rawArea.value = JSON.stringify(payloadState, null, 2);
                                },
                            })
                        );
                    } else if (Array.isArray(def.enum)) {
                        fieldWrap.appendChild(
                            el(
                                "select",
                                {
                                    onchange(evt) {
                                        payloadState[name] = JSON.parse(evt.target.value);
                                        rawArea.value = JSON.stringify(payloadState, null, 2);
                                    },
                                },
                                ...def.enum.map((opt) =>
                                    el("option", {
                                        value: JSON.stringify(opt),
                                        selected: JSON.stringify(payloadState[name]) === JSON.stringify(opt),
                                        textContent: String(opt),
                                    })
                                )
                            )
                        );
                    } else if (def.type === "number" || def.type === "integer") {
                        fieldWrap.appendChild(
                            el("input", {
                                type: "number",
                                step: def.type === "integer" ? "1" : "any",
                                value: payloadState[name] ?? 0,
                                onchange(evt) {
                                    payloadState[name] = evt.target.value === "" ? null : Number(evt.target.value);
                                    rawArea.value = JSON.stringify(payloadState, null, 2);
                                },
                            })
                        );
                    } else if (def.type === "object" || def.type === "array") {
                        fieldWrap.appendChild(
                            el("input", {
                                type: "text",
                                className: "re-mono",
                                value: JSON.stringify(payloadState[name] ?? (def.type === "array" ? [] : {})),
                                onchange(evt) {
                                    try {
                                        payloadState[name] = JSON.parse(evt.target.value);
                                        rawArea.value = JSON.stringify(payloadState, null, 2);
                                        parseErr.textContent = "";
                                    } catch (err) {
                                        parseErr.textContent = `${name}: ${err.message}`;
                                    }
                                },
                            })
                        );
                    } else {
                        fieldWrap.appendChild(
                            el("input", {
                                type: "text",
                                value: payloadState[name] ?? "",
                                onchange(evt) {
                                    payloadState[name] = evt.target.value;
                                    rawArea.value = JSON.stringify(payloadState, null, 2);
                                },
                            })
                        );
                    }
                    inputCard.appendChild(fieldWrap);
                }
            }

            inputCard.appendChild(
                el("div", { className: "re-field" }, el("label", { textContent: "JSON Payload" }), rawArea, parseErr)
            );

            const controls = el(
                "div",
                { className: "re-row" },
                el(
                    "div",
                    { className: "re-field" },
                    el("label", { textContent: "Target" }),
                    el(
                        "select",
                        {
                            onchange(evt) {
                                useCandidate = evt.target.value === "candidate";
                            },
                        },
                        el("option", { value: "candidate", selected: useCandidate || !activeRule, textContent: "Current working candidate" }),
                        activeRule
                            ? el("option", {
                                  value: "saved",
                                  selected: !useCandidate && Boolean(activeRule),
                                  textContent: `Saved ${activeRule.name}@${activeRule.version}`,
                              })
                            : null
                    )
                ),
                el(
                    "div",
                    { className: "re-field" },
                    el("label", { textContent: "Trace level" }),
                    el(
                        "select",
                        {
                            disabled: !canDebug,
                            onchange(evt) {
                                traceLevel = evt.target.value;
                            },
                        },
                        el("option", { value: "off", selected: traceLevel === "off", textContent: "off" }),
                        el("option", { value: "basic", selected: traceLevel === "basic", textContent: "basic" }),
                        el("option", { value: "debug", selected: traceLevel === "debug", textContent: "debug" })
                    )
                )
            );
            inputCard.appendChild(controls);

            const runBtn = el("button", {
                type: "button",
                className: "re-btn re-btn-primary",
                disabled: !canEval,
                textContent: canEval ? "Run dry-run" : "Missing evaluate_rule permission",
                onclick() {
                    let parsed;
                    try {
                        parsed = JSON.parse(rawArea.value);
                        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                            throw new Error("Payload must be a JSON object.");
                        }
                        payloadState = parsed;
                    } catch (err) {
                        parseErr.textContent = `Invalid JSON: ${err.message}`;
                        return;
                    }
                    onRunDryRun({
                        payload: parsed,
                        useCandidate: useCandidate || !activeRule,
                        traceLevel: canDebug ? traceLevel : "off",
                    });
                },
            });
            inputCard.appendChild(runBtn);

            const outCard = el("div", { className: "re-card" });
            outCard.appendChild(el("div", { className: "re-panel-head" }, el("h2", { textContent: "Result" })));
            if (lastError) {
                outCard.appendChild(
                    el(
                        "div",
                        { className: "re-banner is-error", style: "margin-bottom:10px;flex-direction:column;align-items:flex-start;" },
                        el("strong", { textContent: lastError.code || "dry_run_error" }),
                        el("span", { textContent: lastError.message || "Dry-run failed." })
                    )
                );
                if (lastError.counters) {
                    outCard.appendChild(
                        el("div", { className: "re-field" }, el("label", { textContent: "Counters" }), el("pre", { className: "re-pre", textContent: JSON.stringify(lastError.counters, null, 2) }))
                    );
                }
            } else if (lastResult) {
                outCard.appendChild(
                    el(
                        "div",
                        { className: "re-row", style: "margin-bottom:8px;" },
                        el("span", { className: "re-pill re-pill-published", textContent: `Final: ${lastResult.final_state}` }),
                        lastResult.trace_truncated
                            ? el("span", { className: "re-pill re-pill-warn", textContent: "Trace truncated" })
                            : null
                    ),
                    el(
                        "div",
                        { className: "re-field" },
                        el("label", { textContent: "Rule Response" }),
                        el("pre", { className: "re-pre", textContent: JSON.stringify(lastResult.rule_response, null, 2) })
                    ),
                    el(
                        "div",
                        { className: "re-field" },
                        el("label", { textContent: "States Visited" }),
                        el("div", { className: "re-mono re-muted", textContent: (lastResult.states_visited || []).join(" → ") })
                    ),
                    el(
                        "div",
                        { className: "re-field" },
                        el("label", { textContent: "Counters" }),
                        el("pre", { className: "re-pre", textContent: JSON.stringify(lastResult.counters || {}, null, 2) })
                    )
                );
            } else {
                outCard.appendChild(el("div", { className: "re-empty", textContent: "Run a dry-run to inspect output, counters, and execution trace." }));
            }

            grid.appendChild(inputCard);
            grid.appendChild(outCard);
            container.appendChild(grid);
        },
    };
}
