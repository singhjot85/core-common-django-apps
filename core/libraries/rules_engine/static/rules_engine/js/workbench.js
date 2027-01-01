/**
 * Main ES-module controller for the floating dot-grid canvas Interactive Rule Admin workbench.
 */

import { renderActionsEditor, renderPolicySelect } from "./actions.js";
import { createApiClient } from "./api.js";
import { renderDebuggerTab } from "./debugger.js";
import { createEvaluatorController } from "./evaluator.js";
import { renderExpressionEditor } from "./expressions.js";
import { renderSchemasTab } from "./schemas.js";
import { clear, createWorkbenchState, deepClone, el, extractStateFromPointer } from "./state.js";
import { renderCatalog, renderVersionsTab } from "./versions.js";
import { createWorkflowCanvas } from "./workflow_graph.js";

const PANEL_META = {
    states: { title: "States", wide: false },
    configuration: { title: "Configuration", wide: true },
    evaluator: { title: "Evaluator", wide: true },
    debugger: { title: "Debugger", wide: true },
    catalog: { title: "Catalog", wide: false },
    versions: { title: "Versions", wide: true },
};

function readConfig() {
    const script = document.getElementById("re-workbench-config");
    if (!script) {
        return { capabilities: {}, urls: {} };
    }
    return JSON.parse(script.textContent || "{}");
}

function initWorkbench() {
    const root = document.getElementById("re-workbench-root");
    if (!root) {
        return;
    }
    const config = readConfig();
    const api = createApiClient(config.urls || {});
    const store = createWorkbenchState(config);
    const state = store.data;
    let activeLeftPanel = "states";
    let rightPanelOpen = false;

    const nodes = {
        heading: document.getElementById("re-rule-heading"),
        statusBadge: document.getElementById("re-status-badge"),
        versionBadge: document.getElementById("re-version-badge"),
        dirtyBadge: document.getElementById("re-dirty-badge"),
        readonlyBadge: document.getElementById("re-readonly-badge"),
        banner: document.getElementById("re-banner"),
        stage: document.getElementById("re-stage"),
        world: document.getElementById("re-world"),
        edges: document.getElementById("re-edges"),
        canvasNodes: document.getElementById("re-nodes"),
        zoomPct: document.getElementById("re-zoom-pct"),
        leftPanel: document.getElementById("re-left-panel"),
        leftPanelTitle: document.getElementById("re-left-panel-title"),
        leftPanelClose: document.getElementById("re-left-panel-close"),
        rightPanel: document.getElementById("re-right-panel"),
        rightPanelClose: document.getElementById("re-right-panel-close"),
        statesList: document.getElementById("re-states-list"),
        catalogSearch: document.getElementById("re-catalog-search"),
        catalogStatus: document.getElementById("re-catalog-status"),
        catalogList: document.getElementById("re-catalog-list"),
        catalogRefresh: document.getElementById("re-btn-refresh-catalog"),
        btnNew: document.getElementById("re-btn-new"),
        btnClone: document.getElementById("re-btn-clone"),
        btnValidate: document.getElementById("re-btn-validate"),
        btnViewJson: document.getElementById("re-btn-view-json"),
        btnSave: document.getElementById("re-btn-save"),
        btnPublish: document.getElementById("re-btn-publish"),
        btnRetire: document.getElementById("re-btn-retire"),
        btnAddState: document.getElementById("re-btn-add-state"),
        btnDeleteState: document.getElementById("re-btn-delete-state"),
        btnZoomOut: document.getElementById("re-btn-zoom-out"),
        btnZoomIn: document.getElementById("re-btn-zoom-in"),
        btnGraphFit: document.getElementById("re-btn-graph-fit"),
        workflowMeta: document.getElementById("re-workflow-meta"),
        inspectorTitle: document.getElementById("re-inspector-title"),
        inspectorBody: document.getElementById("re-inspector-body"),
        diagnosticsList: document.getElementById("re-diagnostics-list"),
        issueCount: document.getElementById("re-issue-count"),
        schemasRoot: document.getElementById("re-schemas-root"),
        evaluatorRoot: document.getElementById("re-evaluator-root"),
        debuggerRoot: document.getElementById("re-debugger-root"),
        versionsRoot: document.getElementById("re-versions-root"),
        modalBackdrop: document.getElementById("re-modal-backdrop"),
        modalTitle: document.getElementById("re-modal-title"),
        modalBody: document.getElementById("re-modal-body"),
        modalFooter: document.getElementById("re-modal-footer"),
        modalClose: document.getElementById("re-modal-close"),
    };

    const canvas = createWorkflowCanvas({
        stageEl: nodes.stage,
        worldEl: nodes.world,
        edgesEl: nodes.edges,
        nodesEl: nodes.canvasNodes,
        zoomPctEl: nodes.zoomPct,
        onSelectState(name) {
            state.selectedState = name;
            rightPanelOpen = true;
            renderGraph();
            renderStatesList();
            renderInspector();
        },
    });

    const evaluator = createEvaluatorController({ onRunDryRun: runDryRun });

    function showBanner(message, kind = "info") {
        clear(nodes.banner);
        nodes.banner.className = `re-banner is-${kind}`;
        nodes.banner.appendChild(el("span", { textContent: message }));
        nodes.banner.appendChild(
            el("button", {
                type: "button",
                className: "re-btn re-btn-sm",
                textContent: "Dismiss",
                onclick: () => {
                    nodes.banner.hidden = true;
                },
            })
        );
        nodes.banner.hidden = false;
    }

    function openModal(title, bodyNode, buttons) {
        nodes.modalTitle.textContent = title;
        clear(nodes.modalBody);
        nodes.modalBody.appendChild(bodyNode);
        clear(nodes.modalFooter);
        for (const btn of buttons) {
            nodes.modalFooter.appendChild(btn);
        }
        nodes.modalBackdrop.hidden = false;
    }

    function closeModal() {
        nodes.modalBackdrop.hidden = true;
    }

    function components() {
        return (state.metadata && state.metadata.components) || {};
    }

    function updateHeader() {
        const rule = state.activeRule;
        const readOnly = store.isReadOnly();
        const dirty = store.isDirty();
        nodes.heading.textContent = rule ? rule.name : "New Rule Draft";
        nodes.statusBadge.className = `re-pill re-pill-${rule ? rule.status : "neutral"}`;
        nodes.statusBadge.textContent = rule ? rule.status : "unsaved";
        nodes.versionBadge.textContent = rule ? `v${rule.version}` : "";
        nodes.dirtyBadge.hidden = !dirty;
        nodes.readonlyBadge.hidden = !readOnly || !rule;

        nodes.btnNew.disabled = !state.capabilities.add;
        nodes.btnClone.disabled = !rule || !state.capabilities.add;
        nodes.btnValidate.disabled = !state.capabilities.change;
        nodes.btnSave.disabled = !rule || readOnly || !state.capabilities.change;
        nodes.btnPublish.disabled = !rule || rule.status !== "draft" || !state.capabilities.publish_rule;
        nodes.btnRetire.disabled = !rule || rule.status !== "published" || !state.capabilities.retire_rule;
        nodes.btnAddState.disabled = readOnly;
    }

    function setLeftPanel(panelName) {
        if (panelName && activeLeftPanel === panelName && !nodes.leftPanel.hidden) {
            nodes.leftPanel.hidden = true;
            activeLeftPanel = null;
        } else {
            activeLeftPanel = panelName;
            nodes.leftPanel.hidden = !panelName;
        }
        for (const btn of root.querySelectorAll("[data-left-panel]")) {
            btn.classList.toggle("is-active", btn.dataset.leftPanel === activeLeftPanel);
        }
        if (!activeLeftPanel) {
            return;
        }
        const meta = PANEL_META[activeLeftPanel] || PANEL_META.states;
        nodes.leftPanelTitle.textContent = meta.title;
        nodes.leftPanel.classList.toggle("is-wide", Boolean(meta.wide));
        for (const pane of root.querySelectorAll(".re-left-pane")) {
            pane.hidden = pane.id !== `re-pane-${activeLeftPanel}`;
        }
        renderActiveLeftPane();
    }

    function renderWorkflowMeta() {
        clear(nodes.workflowMeta);
        const readOnly = store.isReadOnly();
        const comps = components();
        const stateNames = Object.keys(state.working.rule.states || {});
        const initialSelect = el(
            "select",
            {
                disabled: readOnly,
                onchange(evt) {
                    state.working.rule.initial_state = evt.target.value;
                    renderBuilder();
                    updateHeader();
                },
            },
            ...stateNames.map((n) => el("option", { value: n, selected: state.working.rule.initial_state === n, textContent: n }))
        );
        nodes.workflowMeta.appendChild(
            el("div", { className: "re-field" }, el("label", { textContent: "Initial state" }), initialSelect),
            el(
                "div",
                { className: "re-field" },
                el("label", { textContent: "Description" }),
                el("input", {
                    type: "text",
                    readOnly,
                    value: state.working.description,
                    onchange(evt) {
                        state.working.description = evt.target.value;
                        updateHeader();
                    },
                })
            ),
            renderPolicySelect("Inference", state.working.rule.default_inference_strategy, comps.inference_strategies, {
                readOnly,
                onChange(val) {
                    if (val) state.working.rule.default_inference_strategy = val;
                    else delete state.working.rule.default_inference_strategy;
                    updateHeader();
                },
            }),
            renderPolicySelect("Transition", state.working.rule.default_transition_policy, comps.transition_policies, {
                readOnly,
                onChange(val) {
                    if (val) state.working.rule.default_transition_policy = val;
                    else delete state.working.rule.default_transition_policy;
                    updateHeader();
                },
            }),
            renderPolicySelect("Conflict", state.working.rule.default_conflict_policy, comps.conflict_policies, {
                readOnly,
                onChange(val) {
                    if (val) state.working.rule.default_conflict_policy = val;
                    else delete state.working.rule.default_conflict_policy;
                    updateHeader();
                },
            })
        );
    }

    function renderStatesList() {
        clear(nodes.statesList);
        const states = state.working.rule.states || {};
        const names = Object.keys(states);
        if (!names.length) {
            nodes.statesList.appendChild(el("div", { className: "re-empty", textContent: "No states yet." }));
            return;
        }
        for (const name of names) {
            const def = states[name] || {};
            const count = Array.isArray(def.rules) ? def.rules.length : 0;
            nodes.statesList.appendChild(
                el(
                    "button",
                    {
                        type: "button",
                        className: `re-list-item${name === state.selectedState ? " is-active" : ""}`,
                        onclick() {
                            state.selectedState = name;
                            rightPanelOpen = true;
                            renderGraph();
                            renderStatesList();
                            renderInspector();
                        },
                    },
                    el("span", { className: `re-state-dot${def.terminal ? " is-end" : ""}` }),
                    el(
                        "span",
                        { style: "min-width:0;flex:1;" },
                        el("strong", { style: "display:block;font-size:12px;", textContent: name }),
                        el("small", { className: "re-muted", textContent: `${def.terminal ? "terminal" : "step"} · ${count}r` })
                    )
                )
            );
        }
    }

    function renderInspector() {
        clear(nodes.inspectorBody);
        const name = state.selectedState;
        const states = state.working.rule.states || {};
        nodes.rightPanel.hidden = !rightPanelOpen || !name || !states[name];
        if (nodes.rightPanel.hidden) {
            nodes.btnDeleteState.hidden = true;
            return;
        }
        const readOnly = store.isReadOnly();
        const def = states[name];
        const comps = components();
        const knownPaths = store.collectKnownPaths();
        const stateNames = Object.keys(states);

        nodes.inspectorTitle.textContent = `State: ${name}`;
        nodes.btnDeleteState.hidden = readOnly || stateNames.length <= 1;

        nodes.inspectorBody.appendChild(
            el(
                "div",
                { className: "re-row", style: "margin-bottom:8px;" },
                el(
                    "label",
                    { style: "display:flex;align-items:center;gap:6px;font-size:12px;" },
                    el("input", {
                        type: "checkbox",
                        checked: Boolean(def.terminal),
                        disabled: readOnly,
                        style: "width:auto;",
                        onchange(evt) {
                            def.terminal = evt.target.checked;
                            renderBuilder();
                            updateHeader();
                        },
                    }),
                    "Terminal state"
                )
            ),
            el(
                "div",
                { className: "re-row" },
                renderPolicySelect("Inference strategy", def.inference_strategy, comps.inference_strategies, {
                    readOnly,
                    onChange(val) {
                        if (val) def.inference_strategy = val;
                        else delete def.inference_strategy;
                        updateHeader();
                    },
                }),
                renderPolicySelect("Conflict policy", def.conflict_policy, comps.conflict_policies, {
                    readOnly,
                    onChange(val) {
                        if (val) def.conflict_policy = val;
                        else delete def.conflict_policy;
                        updateHeader();
                    },
                })
            )
        );

        const rules = Array.isArray(def.rules) ? def.rules : (def.rules = []);
        nodes.inspectorBody.appendChild(
            el(
                "div",
                { className: "re-panel-head", style: "margin-top:10px;" },
                el("h2", { textContent: `Atomic Rules (${rules.length})` }),
                readOnly
                    ? null
                    : el("button", {
                          type: "button",
                          className: "re-btn re-btn-sm",
                          textContent: "+ Rule",
                          onclick() {
                              rules.push({
                                  id: `rule_${rules.length + 1}`,
                                  priority: rules.length + 1,
                                  when: { op: "eq", left: { path: "input." }, right: "" },
                                  actions: [],
                              });
                              renderInspector();
                              renderGraph();
                              renderStatesList();
                              updateHeader();
                          },
                      })
            )
        );

        rules.forEach((ruleItem, idx) => {
            const card = el(
                "div",
                { className: "re-subcard" },
                el(
                    "div",
                    { className: "re-subcard-head" },
                    el("strong", { className: "re-mono", textContent: ruleItem.id || `rule_${idx + 1}` }),
                    readOnly
                        ? null
                        : el("button", {
                              type: "button",
                              className: "re-btn re-btn-sm re-btn-danger",
                              textContent: "Remove",
                              onclick() {
                                  rules.splice(idx, 1);
                                  renderInspector();
                                  renderGraph();
                                  renderStatesList();
                                  updateHeader();
                              },
                          })
                ),
                el(
                    "div",
                    { className: "re-row" },
                    el(
                        "div",
                        { className: "re-field" },
                        el("label", { textContent: "Rule ID" }),
                        el("input", {
                            type: "text",
                            className: "re-mono",
                            readOnly,
                            value: ruleItem.id || "",
                            onchange(evt) {
                                ruleItem.id = evt.target.value;
                                renderInspector();
                                updateHeader();
                            },
                        })
                    ),
                    el(
                        "div",
                        { className: "re-field" },
                        el("label", { textContent: "Priority" }),
                        el("input", {
                            type: "number",
                            readOnly,
                            value: ruleItem.priority ?? idx + 1,
                            onchange(evt) {
                                ruleItem.priority = Number(evt.target.value);
                                updateHeader();
                            },
                        })
                    )
                )
            );
            const whenBox = el("div");
            renderExpressionEditor(whenBox, {
                value: ruleItem.when !== undefined ? ruleItem.when : true,
                readOnly,
                knownPaths,
                functions: comps.functions || [],
                label: "When condition",
                onChange(nextWhen) {
                    ruleItem.when = nextWhen;
                    updateHeader();
                    renderInspector();
                },
            });
            const actionsBox = el("div");
            renderActionsEditor(actionsBox, {
                actions: ruleItem.actions || [],
                actionDefs: comps.actions || [],
                functions: comps.functions || [],
                knownPaths,
                readOnly,
                onChange(nextActions) {
                    ruleItem.actions = nextActions;
                    updateHeader();
                    renderInspector();
                },
            });
            card.appendChild(whenBox);
            card.appendChild(actionsBox);
            nodes.inspectorBody.appendChild(card);
        });

        const transitions = Array.isArray(def.transitions) ? def.transitions : (def.transitions = []);
        nodes.inspectorBody.appendChild(
            el(
                "div",
                { className: "re-panel-head", style: "margin-top:10px;" },
                el("h2", { textContent: `Transitions (${transitions.length})` }),
                readOnly
                    ? null
                    : el("button", {
                          type: "button",
                          className: "re-btn re-btn-sm",
                          textContent: "+ Transition",
                          onclick() {
                              transitions.push({ target: stateNames[0] || name });
                              renderBuilder();
                              updateHeader();
                          },
                      })
            )
        );
        transitions.forEach((tr, idx) => {
            const tCard = el(
                "div",
                { className: "re-subcard" },
                el(
                    "div",
                    { className: "re-subcard-head" },
                    el("span", { className: "re-muted", textContent: `Order #${idx + 1}` }),
                    readOnly
                        ? null
                        : el("button", {
                              type: "button",
                              className: "re-btn re-btn-sm re-btn-danger",
                              textContent: "Remove",
                              onclick() {
                                  transitions.splice(idx, 1);
                                  renderBuilder();
                                  updateHeader();
                              },
                          })
                ),
                el(
                    "div",
                    { className: "re-field" },
                    el("label", { textContent: "Target state" }),
                    el(
                        "select",
                        {
                            disabled: readOnly,
                            onchange(evt) {
                                tr.target = evt.target.value;
                                renderGraph();
                                updateHeader();
                            },
                        },
                        ...stateNames.map((sn) => el("option", { value: sn, selected: tr.target === sn, textContent: sn }))
                    )
                )
            );
            const condBox = el("div");
            renderExpressionEditor(condBox, {
                value: tr.when !== undefined ? tr.when : true,
                readOnly,
                knownPaths,
                functions: comps.functions || [],
                label: "Transition guard (when)",
                onChange(nextWhen) {
                    tr.when = nextWhen;
                    renderGraph();
                    updateHeader();
                    renderInspector();
                },
            });
            tCard.appendChild(condBox);
            nodes.inspectorBody.appendChild(tCard);
        });
    }

    function renderGraph() {
        canvas.render({
            rule: state.working.rule,
            selectedState: state.selectedState,
            issuesByState: state.issuesByState,
            debugActiveState: state.debugActiveState,
            debugActiveEdge: state.debugActiveEdge,
        });
    }

    function renderDiagnostics() {
        clear(nodes.diagnosticsList);
        const issues = state.issues || [];
        nodes.issueCount.textContent = String(issues.length);
        if (!issues.length) {
            nodes.diagnosticsList.appendChild(el("div", { className: "re-muted", textContent: "No validation issues." }));
            return;
        }
        for (const issue of issues) {
            nodes.diagnosticsList.appendChild(
                el(
                    "button",
                    {
                        type: "button",
                        className: "re-issue-item",
                        onclick() {
                            const targetState = extractStateFromPointer(issue.path);
                            if (targetState && state.working.rule.states[targetState]) {
                                state.selectedState = targetState;
                                rightPanelOpen = true;
                                renderGraph();
                                renderStatesList();
                                renderInspector();
                            }
                        },
                    },
                    el("strong", { textContent: issue.code }),
                    el("span", { textContent: issue.message }),
                    el("span", { className: "re-mono re-muted", textContent: issue.path || "/" })
                )
            );
        }
    }

    function renderBuilder() {
        renderWorkflowMeta();
        renderStatesList();
        renderGraph();
        renderInspector();
        renderDiagnostics();
    }

    function renderActiveLeftPane() {
        if (activeLeftPanel === "states") {
            renderWorkflowMeta();
            renderStatesList();
            renderDiagnostics();
        } else if (activeLeftPanel === "configuration") {
            renderSchemasTab(nodes.schemasRoot, {
                working: state.working,
                readOnly: store.isReadOnly(),
                onChange() {
                    updateHeader();
                    renderGraph();
                    renderActiveLeftPane();
                },
            });
        } else if (activeLeftPanel === "evaluator") {
            evaluator.render(nodes.evaluatorRoot, {
                working: state.working,
                activeRule: state.activeRule,
                capabilities: state.capabilities,
            });
        } else if (activeLeftPanel === "debugger") {
            const traceData = state.lastDryRun || {};
            renderDebuggerTab(nodes.debuggerRoot, {
                trace: traceData.trace || [],
                traceTruncated: Boolean(traceData.trace_truncated),
                counters: traceData.counters || null,
                stepIndex: state.debugStepIndex,
                canDebug: Boolean(state.capabilities.debug_rule),
                onStepChange(nextIdx) {
                    state.debugStepIndex = nextIdx;
                    const evt = (traceData.trace || [])[nextIdx];
                    state.debugActiveState = evt && evt.state ? evt.state : null;
                    renderActiveLeftPane();
                    renderGraph();
                },
            });
        } else if (activeLeftPanel === "versions") {
            renderVersionsTab(nodes.versionsRoot, {
                activeRule: state.activeRule,
                versions: state.versions,
                capabilities: state.capabilities,
                onOpenRule: openRule,
                onCloneRule: (ver) => cloneRule(ver.id),
                onPublishRule: (ver) => confirmLifecycle("publish", ver),
                onRetireRule: (ver) => confirmLifecycle("retire", ver),
            });
        }
    }

    async function refreshCatalog() {
        try {
            const data = await api.listRules({
                q: nodes.catalogSearch.value.trim(),
                status: nodes.catalogStatus.value,
            });
            state.catalog = data.catalog || [];
            renderCatalog(nodes.catalogList, {
                catalog: state.catalog,
                activeRuleId: state.activeRule ? state.activeRule.id : null,
                onOpenRule: openRule,
            });
        } catch (err) {
            showBanner(err.message, "error");
        }
    }

    async function openRule(ruleId) {
        try {
            const data = await api.getRule(ruleId);
            store.loadRule(data.rule, data.versions || []);
            rightPanelOpen = false;
            updateHeader();
            renderBuilder();
            canvas.resetLayout();
            renderActiveLeftPane();
            renderCatalog(nodes.catalogList, {
                catalog: state.catalog,
                activeRuleId: ruleId,
                onOpenRule: openRule,
            });
        } catch (err) {
            showBanner(err.message, "error");
        }
    }

    function openViewDefinitionModal() {
        const snapshot = {
            description: state.working.description,
            input_schema: state.working.input_schema,
            output_schema: state.working.output_schema,
            context: state.working.context,
            rule: state.working.rule,
        };
        const formatted = JSON.stringify(snapshot, null, 2);
        const body = el("pre", { className: "re-pre", style: "max-height:60vh;", textContent: formatted });
        openModal("Canonical Rule Definition", body, [
            el("button", {
                type: "button",
                className: "re-btn",
                textContent: "Copy JSON",
                async onclick() {
                    if (navigator.clipboard && navigator.clipboard.writeText) {
                        await navigator.clipboard.writeText(formatted);
                        showBanner("Copied canonical definition JSON to clipboard.", "success");
                    }
                },
            }),
            el("button", { type: "button", className: "re-btn re-btn-primary", textContent: "Close", onclick: closeModal }),
        ]);
    }

    function openNewDraftModal() {
        const nameInput = el("input", { type: "text", className: "re-mono", placeholder: "my_rule_name" });
        const descInput = el("input", { type: "text", placeholder: "Initial draft description" });
        const body = el(
            "div",
            {},
            el("div", { className: "re-field" }, el("label", { textContent: "Rule name" }), nameInput),
            el("div", { className: "re-field" }, el("label", { textContent: "Description" }), descInput)
        );
        openModal("Create new rule draft", body, [
            el("button", { type: "button", className: "re-btn", textContent: "Cancel", onclick: closeModal }),
            el("button", {
                type: "button",
                className: "re-btn re-btn-primary",
                textContent: "Create draft",
                async onclick() {
                    const name = nameInput.value.trim();
                    if (!name) {
                        nameInput.focus();
                        return;
                    }
                    try {
                        const data = await api.createDraft({
                            name,
                            description: descInput.value.trim(),
                            rule: deepClone(state.working.rule),
                            context: deepClone(state.working.context),
                            input_schema: deepClone(state.working.input_schema),
                            output_schema: deepClone(state.working.output_schema),
                        });
                        closeModal();
                        store.loadRule(data.rule, data.versions || []);
                        updateHeader();
                        renderBuilder();
                        canvas.resetLayout();
                        await refreshCatalog();
                        showBanner(`Created draft ${data.rule.name} v${data.rule.version}.`, "success");
                    } catch (err) {
                        showBanner(err.message, "error");
                    }
                },
            }),
        ]);
    }

    async function saveDraft() {
        if (!state.activeRule || store.isReadOnly()) return;
        try {
            const data = await api.saveRule(state.activeRule.id, {
                revision_token: state.revisionToken,
                description: state.working.description,
                rule: state.working.rule,
                context: state.working.context,
                input_schema: state.working.input_schema,
                output_schema: state.working.output_schema,
            });
            store.markSaved(data.rule);
            updateHeader();
            await refreshCatalog();
            showBanner(`Saved ${data.rule.name} v${data.rule.version}.`, "success");
        } catch (err) {
            showBanner(err.message, "error");
        }
    }

    async function validateCurrent() {
        const candidate = store.getCandidatePayload();
        try {
            const data = state.activeRule
                ? await api.validateRule(state.activeRule.id, candidate)
                : await api.validateCandidate(candidate);
            store.setIssues(data.issues || []);
            renderDiagnostics();
            renderGraph();
            if (data.valid) {
                showBanner("Workflow check passed with 0 issues.", "success");
            } else {
                setLeftPanel("states");
                showBanner(`Workflow check found ${data.issues.length} issue(s).`, "warn");
            }
        } catch (err) {
            showBanner(err.message, "error");
        }
    }

    async function cloneRule(ruleId) {
        try {
            const data = await api.cloneRule(ruleId);
            store.loadRule(data.rule, data.versions || []);
            updateHeader();
            renderBuilder();
            canvas.resetLayout();
            await refreshCatalog();
            showBanner(`Cloned into new draft v${data.rule.version}.`, "success");
        } catch (err) {
            showBanner(err.message, "error");
        }
    }

    function confirmLifecycle(action, ruleRec) {
        const label = action === "publish" ? "Publish" : "Retire";
        const body = el("p", {
            textContent:
                action === "publish"
                    ? `Publish ${ruleRec.name} v${ruleRec.version}? Published versions become immutable.`
                    : `Retire ${ruleRec.name} v${ruleRec.version}? Latest lookups will stop resolving to it.`,
        });
        openModal(`${label} rule version`, body, [
            el("button", { type: "button", className: "re-btn", textContent: "Cancel", onclick: closeModal }),
            el("button", {
                type: "button",
                className: `re-btn ${action === "publish" ? "re-btn-success" : "re-btn-danger"}`,
                textContent: label,
                async onclick() {
                    closeModal();
                    try {
                        const data =
                            action === "publish"
                                ? await api.publishRule(ruleRec.id, ruleRec.revision_token)
                                : await api.retireRule(ruleRec.id, ruleRec.revision_token);
                        store.loadRule(data.rule, data.versions || []);
                        updateHeader();
                        renderBuilder();
                        renderActiveLeftPane();
                        await refreshCatalog();
                        showBanner(`${label}ed ${data.rule.name} v${data.rule.version}.`, "success");
                    } catch (err) {
                        if (err.issues && err.issues.length) {
                            store.setIssues(err.issues);
                            renderDiagnostics();
                            renderGraph();
                        }
                        showBanner(err.message, "error");
                    }
                },
            }),
        ]);
    }

    async function runDryRun({ payload, useCandidate, traceLevel }) {
        try {
            const body = { payload, trace_level: traceLevel };
            if (useCandidate) {
                body.candidate = store.getCandidatePayload();
            }
            const data = state.activeRule
                ? await api.dryRunRule(state.activeRule.id, body)
                : await api.dryRunCandidate(body);
            state.lastDryRun = data.result;
            state.debugStepIndex = 0;
            const firstEvt = (data.result.trace || [])[0];
            state.debugActiveState = firstEvt && firstEvt.state ? firstEvt.state : null;
            evaluator.setOutcome({ result: data.result, error: null });
            renderActiveLeftPane();
            renderGraph();
            showBanner(`Dry-run completed (final state: ${data.result.final_state}).`, "success");
        } catch (err) {
            state.lastDryRun = err.trace ? { trace: err.trace, trace_truncated: err.traceTruncated, counters: err.counters } : null;
            evaluator.setOutcome({ result: null, error: err });
            renderActiveLeftPane();
            showBanner(err.message, "error");
        }
    }

    // Wire toolbar & floating panel events
    for (const btn of root.querySelectorAll("[data-left-panel]")) {
        btn.addEventListener("click", () => setLeftPanel(btn.dataset.leftPanel));
    }
    nodes.leftPanelClose.addEventListener("click", () => setLeftPanel(null));
    nodes.rightPanelClose.addEventListener("click", () => {
        rightPanelOpen = false;
        nodes.rightPanel.hidden = true;
    });
    nodes.catalogRefresh.addEventListener("click", refreshCatalog);
    nodes.catalogSearch.addEventListener("input", () => {
        window.clearTimeout(nodes.catalogSearch._timer);
        nodes.catalogSearch._timer = window.setTimeout(refreshCatalog, 220);
    });
    nodes.catalogStatus.addEventListener("change", refreshCatalog);
    nodes.btnNew.addEventListener("click", openNewDraftModal);
    nodes.btnClone.addEventListener("click", () => state.activeRule && cloneRule(state.activeRule.id));
    nodes.btnValidate.addEventListener("click", validateCurrent);
    nodes.btnViewJson.addEventListener("click", openViewDefinitionModal);
    nodes.btnSave.addEventListener("click", saveDraft);
    nodes.btnPublish.addEventListener("click", () => state.activeRule && confirmLifecycle("publish", state.activeRule));
    nodes.btnRetire.addEventListener("click", () => state.activeRule && confirmLifecycle("retire", state.activeRule));
    nodes.btnAddState.addEventListener("click", () => {
        if (store.isReadOnly()) return;
        const nameInput = el("input", { type: "text", className: "re-mono", placeholder: "review_state" });
        openModal(
            "Add workflow state",
            el("div", { className: "re-field" }, el("label", { textContent: "State name" }), nameInput),
            [
                el("button", { type: "button", className: "re-btn", textContent: "Cancel", onclick: closeModal }),
                el("button", {
                    type: "button",
                    className: "re-btn re-btn-primary",
                    textContent: "Add state",
                    onclick() {
                        const name = nameInput.value.trim();
                        if (!name || state.working.rule.states[name]) {
                            nameInput.focus();
                            return;
                        }
                        state.working.rule.states[name] = { terminal: false, rules: [], transitions: [] };
                        state.selectedState = name;
                        rightPanelOpen = true;
                        closeModal();
                        renderBuilder();
                        updateHeader();
                    },
                }),
            ]
        );
    });
    nodes.btnDeleteState.addEventListener("click", () => {
        if (store.isReadOnly() || !state.selectedState) return;
        const removed = state.selectedState;
        delete state.working.rule.states[removed];
        const remaining = Object.keys(state.working.rule.states);
        if (state.working.rule.initial_state === removed) {
            state.working.rule.initial_state = remaining[0] || "";
        }
        state.selectedState = remaining[0] || null;
        rightPanelOpen = false;
        renderBuilder();
        updateHeader();
    });
    nodes.btnZoomOut.addEventListener("click", () => canvas.zoomBy(-0.12));
    nodes.btnZoomIn.addEventListener("click", () => canvas.zoomBy(0.12));
    nodes.btnGraphFit.addEventListener("click", () => canvas.fitView());
    nodes.modalClose.addEventListener("click", closeModal);
    document.addEventListener("keydown", (evt) => {
        if (evt.key === "Escape" && !nodes.modalBackdrop.hidden) {
            closeModal();
        } else if ((evt.metaKey || evt.ctrlKey) && evt.key.toLowerCase() === "s") {
            evt.preventDefault();
            saveDraft();
        }
    });

    // Bootstrap
    (async () => {
        try {
            state.metadata = await api.getMetadata();
            if (state.metadata.capabilities) {
                state.capabilities = state.metadata.capabilities;
            }
        } catch (err) {
            showBanner(err.message, "error");
        }
        await refreshCatalog();
        if (config.initialRuleId) {
            await openRule(config.initialRuleId);
        } else {
            updateHeader();
            renderBuilder();
            canvas.fitView();
        }
    })();
}

initWorkbench();
