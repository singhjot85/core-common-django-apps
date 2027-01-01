/**
 * Catalog sidebar rendering, version history table, structured JSON diff
 * comparison, and lifecycle controls (clone, publish, retire).
 */

import { clear, el, stableStringify } from "./state.js";

function computeStructuredDiff(leftObj, rightObj, prefix = "") {
    const diffs = [];
    const l = leftObj && typeof leftObj === "object" ? leftObj : {};
    const r = rightObj && typeof rightObj === "object" ? rightObj : {};
    const keys = new Set([...Object.keys(l), ...Object.keys(r)]);
    for (const key of Array.from(keys).sort()) {
        const path = prefix ? `${prefix}.${key}` : key;
        const hasL = Object.prototype.hasOwnProperty.call(l, key);
        const hasR = Object.prototype.hasOwnProperty.call(r, key);
        if (!hasL && hasR) {
            diffs.push({ kind: "add", path, left: undefined, right: r[key] });
        } else if (hasL && !hasR) {
            diffs.push({ kind: "remove", path, left: l[key], right: undefined });
        } else if (stableStringify(l[key]) !== stableStringify(r[key])) {
            const bothObjects =
                l[key] && r[key] && typeof l[key] === "object" && typeof r[key] === "object" &&
                !Array.isArray(l[key]) && !Array.isArray(r[key]);
            if (bothObjects) {
                diffs.push(...computeStructuredDiff(l[key], r[key], path));
            } else {
                diffs.push({ kind: "change", path, left: l[key], right: r[key] });
            }
        }
    }
    return diffs;
}

export function renderCatalog(container, { catalog, activeRuleId, onOpenRule }) {
    clear(container);
    if (!Array.isArray(catalog) || !catalog.length) {
        container.appendChild(el("div", { className: "re-empty", textContent: "No rules found in this tenant." }));
        return;
    }
    for (const group of catalog) {
        const card = el(
            "div",
            { className: "re-catalog-group" },
            el(
                "div",
                { className: "re-catalog-group-head" },
                el("span", { textContent: group.name }),
                el("span", { className: "re-muted", textContent: `${group.version_count}v` })
            )
        );
        for (const ver of group.versions || []) {
            card.appendChild(
                el(
                    "button",
                    {
                        type: "button",
                        className: `re-catalog-item${ver.id === activeRuleId ? " is-selected" : ""}`,
                        onclick: () => onOpenRule(ver.id),
                    },
                    el("span", { className: "re-mono", textContent: `v${ver.version}` }),
                    el("span", { className: `re-pill re-pill-${ver.status}`, textContent: ver.status })
                )
            );
        }
        container.appendChild(card);
    }
}

export function renderVersionsTab(container, { activeRule, versions, capabilities, onOpenRule, onCloneRule, onPublishRule, onRetireRule }) {
    clear(container);
    if (!activeRule) {
        container.appendChild(
            el("div", { className: "re-card" }, el("div", { className: "re-empty", textContent: "Load or create a rule to view versions and compare diffs." }))
        );
        return;
    }
    const list = Array.isArray(versions) && versions.length ? versions : [activeRule];

    const historyCard = el("div", { className: "re-card", style: "margin-bottom:12px;" });
    historyCard.appendChild(
        el("div", { className: "re-panel-head" }, el("h2", { textContent: `Versions for ${activeRule.name}` }))
    );
    const table = el(
        "table",
        { className: "re-table" },
        el(
            "thead",
            {},
            el(
                "tr",
                {},
                el("th", { textContent: "Version" }),
                el("th", { textContent: "Status" }),
                el("th", { textContent: "Description" }),
                el("th", { textContent: "Modified" }),
                el("th", { textContent: "Actions" })
            )
        )
    );
    const tbody = el("tbody");
    for (const ver of list) {
        tbody.appendChild(
            el(
                "tr",
                {},
                el("td", { className: "re-mono", textContent: `v${ver.version}` }),
                el("td", {}, el("span", { className: `re-pill re-pill-${ver.status}`, textContent: ver.status })),
                el("td", { textContent: ver.description || "—" }),
                el("td", { className: "re-muted", textContent: ver.modified ? ver.modified.slice(0, 19).replace("T", " ") : "—" }),
                el(
                    "td",
                    {},
                    el(
                        "div",
                        { className: "re-inline-actions" },
                        el("button", {
                            type: "button",
                            className: "re-btn re-btn-sm",
                            disabled: ver.id === activeRule.id,
                            textContent: ver.id === activeRule.id ? "Open" : "Load",
                            onclick: () => onOpenRule(ver.id),
                        }),
                        capabilities.add
                            ? el("button", {
                                  type: "button",
                                  className: "re-btn re-btn-sm",
                                  textContent: "Clone",
                                  onclick: () => onCloneRule(ver),
                              })
                            : null,
                        ver.status === "draft" && capabilities.publish_rule
                            ? el("button", {
                                  type: "button",
                                  className: "re-btn re-btn-sm re-btn-success",
                                  textContent: "Publish",
                                  onclick: () => onPublishRule(ver),
                              })
                            : null,
                        ver.status === "published" && capabilities.retire_rule
                            ? el("button", {
                                  type: "button",
                                  className: "re-btn re-btn-sm re-btn-danger",
                                  textContent: "Retire",
                                  onclick: () => onRetireRule(ver),
                              })
                            : null
                    )
                )
            )
        );
    }
    table.appendChild(tbody);
    historyCard.appendChild(table);
    container.appendChild(historyCard);

    if (list.length >= 2) {
        let leftId = list[1].id;
        let rightId = list[0].id;
        const diffCard = el("div", { className: "re-card" });
        const diffBody = el("div");

        const renderDiff = () => {
            clear(diffBody);
            const leftRec = list.find((v) => v.id === leftId);
            const rightRec = list.find((v) => v.id === rightId);
            if (!leftRec || !rightRec) return;
            const snapshot = (rec) => ({
                description: rec.description,
                input_schema: rec.input_schema,
                output_schema: rec.output_schema,
                rule: rec.rule,
                context: rec.context,
            });
            const diffs = computeStructuredDiff(snapshot(leftRec), snapshot(rightRec));
            if (!diffs.length) {
                diffBody.appendChild(el("div", { className: "re-empty", textContent: "No differences between selected versions." }));
                return;
            }
            const dt = el("table", { className: "re-table" });
            dt.appendChild(
                el("thead", {}, el("tr", {}, el("th", { textContent: "Path" }), el("th", { textContent: `v${leftRec.version}` }), el("th", { textContent: `v${rightRec.version}` })))
            );
            const dtb = el("tbody");
            for (const d of diffs) {
                dtb.appendChild(
                    el(
                        "tr",
                        { className: `re-diff-${d.kind}` },
                        el("td", { className: "re-mono", textContent: d.path }),
                        el("td", { className: "re-mono", textContent: d.left === undefined ? "(absent)" : JSON.stringify(d.left) }),
                        el("td", { className: "re-mono", textContent: d.right === undefined ? "(absent)" : JSON.stringify(d.right) })
                    )
                );
            }
            dt.appendChild(dtb);
            diffBody.appendChild(dt);
        };

        diffCard.appendChild(
            el(
                "div",
                { className: "re-panel-head" },
                el("h2", { textContent: "Compare Versions" }),
                el(
                    "div",
                    { className: "re-inline-actions" },
                    el(
                        "select",
                        {
                            onchange(evt) {
                                leftId = evt.target.value;
                                renderDiff();
                            },
                        },
                        ...list.map((v) => el("option", { value: v.id, selected: v.id === leftId, textContent: `v${v.version} (${v.status})` }))
                    ),
                    el("span", { className: "re-muted", textContent: "vs" }),
                    el(
                        "select",
                        {
                            onchange(evt) {
                                rightId = evt.target.value;
                                renderDiff();
                            },
                        },
                        ...list.map((v) => el("option", { value: v.id, selected: v.id === rightId, textContent: `v${v.version} (${v.status})` }))
                    )
                )
            ),
            diffBody
        );
        renderDiff();
        container.appendChild(diffCard);
    }
}
