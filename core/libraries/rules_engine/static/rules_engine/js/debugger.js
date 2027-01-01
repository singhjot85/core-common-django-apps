/**
 * Interactive recorded-trace replay debugger with timeline, step controls,
 * mutation diff display, truncation warning, and graph highlight callbacks.
 */

import { clear, el } from "./state.js";

export function renderDebuggerTab(container, { trace, traceTruncated, counters, stepIndex, onStepChange, canDebug }) {
    clear(container);
    if (!canDebug) {
        container.appendChild(
            el(
                "div",
                { className: "re-card" },
                el("div", { className: "re-empty", textContent: "Execution trace debugging requires the debug_rule permission." })
            )
        );
        return;
    }

    const events = Array.isArray(trace) ? trace : [];
    if (!events.length) {
        container.appendChild(
            el(
                "div",
                { className: "re-card" },
                el("div", { className: "re-empty", textContent: "No trace recorded yet. Run a dry-run in the Evaluator tab with trace level 'basic' or 'debug'." })
            )
        );
        return;
    }

    if (traceTruncated) {
        container.appendChild(
            el("div", {
                className: "re-banner is-warn",
                style: "margin-bottom:10px;",
                textContent: "Trace was truncated because it reached the configured event or byte cap. Execution counters remain complete.",
            })
        );
    }

    const clampedIdx = Math.max(0, Math.min(stepIndex, events.length - 1));
    const current = events[clampedIdx];

    const controls = el(
        "div",
        { className: "re-card", style: "margin-bottom:12px;" },
        el(
            "div",
            { className: "re-panel-head" },
            el("h2", { textContent: `Trace Replay (${clampedIdx + 1} / ${events.length})` }),
            el(
                "div",
                { className: "re-inline-actions" },
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-sm",
                    disabled: clampedIdx === 0,
                    textContent: "Reset",
                    onclick: () => onStepChange(0),
                }),
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-sm",
                    disabled: clampedIdx === 0,
                    textContent: "Prev",
                    onclick: () => onStepChange(clampedIdx - 1),
                }),
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-sm re-btn-primary",
                    disabled: clampedIdx >= events.length - 1,
                    textContent: "Next",
                    onclick: () => onStepChange(clampedIdx + 1),
                })
            )
        ),
        counters
            ? el("div", { className: "re-mono re-muted", textContent: JSON.stringify(counters) })
            : null
    );
    container.appendChild(controls);

    const grid = el("div", { className: "re-split-grid" });
    const timelineCard = el("div", { className: "re-card" });
    timelineCard.appendChild(el("div", { className: "re-panel-head" }, el("h2", { textContent: "Events" })));
    const list = el("div", { className: "re-timeline" });
    events.forEach((evt, idx) => {
        const label = [evt.event, evt.state ? `@${evt.state}` : "", evt.rule_id ? `#${evt.rule_id}` : ""].filter(Boolean).join(" ");
        list.appendChild(
            el(
                "button",
                {
                    type: "button",
                    className: `re-trace-step${idx === clampedIdx ? " is-active" : ""}`,
                    onclick: () => onStepChange(idx),
                },
                el("span", { className: "re-mono", textContent: `${evt.sequence ?? idx}. ${label}` }),
                evt.state ? el("span", { className: "re-muted", textContent: evt.state }) : null
            )
        );
    });
    timelineCard.appendChild(list);

    const detailCard = el("div", { className: "re-card" });
    detailCard.appendChild(
        el("div", { className: "re-panel-head" }, el("h2", { textContent: `Event #${current.sequence ?? clampedIdx}: ${current.event}` }))
    );
    detailCard.appendChild(
        el(
            "div",
            { className: "re-meta-row", style: "margin-bottom:8px;" },
            current.state ? el("span", { className: "re-pill re-pill-info", textContent: `state: ${current.state}` }) : null,
            current.rule_id ? el("span", { className: "re-pill re-pill-neutral", textContent: `rule: ${current.rule_id}` }) : null
        ),
        el("pre", { className: "re-pre", textContent: JSON.stringify(current.data || {}, null, 2) })
    );

    grid.appendChild(timelineCard);
    grid.appendChild(detailCard);
    container.appendChild(grid);
}
