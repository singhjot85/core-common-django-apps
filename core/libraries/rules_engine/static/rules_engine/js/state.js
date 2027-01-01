/**
 * Shared DOM helpers, lossless canonical DSL hydration/serialization, dirty
 * tracking, revision token state, and RFC 6901 validation issue indexing.
 */

export function deepClone(value) {
    if (value === undefined) {
        return undefined;
    }
    return JSON.parse(JSON.stringify(value));
}

export function clear(node) {
    while (node.firstChild) {
        node.removeChild(node.firstChild);
    }
}

export function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    if (attrs && typeof attrs === "object") {
        for (const [key, value] of Object.entries(attrs)) {
            if (value === null || value === undefined || value === false) {
                continue;
            }
            if (key === "className") {
                node.className = value;
            } else if (key === "textContent") {
                node.textContent = String(value);
            } else if (key === "dataset" && typeof value === "object") {
                for (const [dKey, dVal] of Object.entries(value)) {
                    node.dataset[dKey] = String(dVal);
                }
            } else if (key.startsWith("on") && typeof value === "function") {
                node.addEventListener(key.slice(2).toLowerCase(), value);
            } else if (key === "checked" || key === "disabled" || key === "selected" || key === "readOnly" || key === "hidden") {
                node[key] = Boolean(value);
            } else if (key === "value") {
                node.value = String(value);
            } else {
                node.setAttribute(key, value === true ? "" : String(value));
            }
        }
    }
    for (const child of children) {
        if (child === null || child === undefined || child === false) {
            continue;
        }
        if (Array.isArray(child)) {
            for (const nested of child) {
                if (nested !== null && nested !== undefined && nested !== false) {
                    node.appendChild(nested instanceof Node ? nested : document.createTextNode(String(nested)));
                }
            }
        } else {
            node.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
        }
    }
    return node;
}

export function stableStringify(value) {
    return JSON.stringify(value, (_key, val) => {
        if (val && typeof val === "object" && !Array.isArray(val)) {
            const sorted = {};
            for (const k of Object.keys(val).sort()) {
                sorted[k] = val[k];
            }
            return sorted;
        }
        return val;
    });
}

export function unescapeJsonPointer(segment) {
    return String(segment).replace(/~1/g, "/").replace(/~0/g, "~");
}

export function parseJsonPointer(pointer) {
    if (!pointer || typeof pointer !== "string") {
        return [];
    }
    if (!pointer.startsWith("/")) {
        return [pointer];
    }
    return pointer
        .slice(1)
        .split("/")
        .map(unescapeJsonPointer);
}

export function extractStateFromPointer(pointer) {
    const parts = parseJsonPointer(pointer);
    const idx = parts.indexOf("states");
    if (idx !== -1 && parts.length > idx + 1) {
        return parts[idx + 1];
    }
    return null;
}

export function defaultRuleDocument() {
    return {
        version: "1.0",
        initial_state: "start",
        states: {
            start: {
                terminal: true,
                rules: [],
                transitions: [],
            },
        },
    };
}

export function ensureWorkingSnapshot(raw) {
    const rule = raw && typeof raw.rule === "object" && raw.rule !== null
        ? deepClone(raw.rule)
        : defaultRuleDocument();
    if (!rule.states || typeof rule.states !== "object") {
        rule.states = {};
    }
    const inputSchema = raw && typeof raw.input_schema === "object" && raw.input_schema !== null
        ? deepClone(raw.input_schema)
        : { type: "object", properties: {} };
    const outputSchema = raw && typeof raw.output_schema === "object" && raw.output_schema !== null
        ? deepClone(raw.output_schema)
        : { type: "object", properties: {} };
    const context = raw && typeof raw.context === "object" && raw.context !== null
        ? deepClone(raw.context)
        : {};
    return {
        description: raw && typeof raw.description === "string" ? raw.description : "",
        input_schema: inputSchema,
        output_schema: outputSchema,
        rule,
        context,
    };
}

export function createWorkbenchState(config) {
    const state = {
        config,
        capabilities: config.capabilities || {},
        limits: config.limits || {},
        metadata: null,
        catalog: [],
        versions: [],
        activeRule: null,
        revisionToken: "",
        working: ensureWorkingSnapshot(null),
        savedDigest: "",
        selectedState: "start",
        selectedTab: "builder",
        issues: [],
        issuesByState: {},
        lastDryRun: null,
        debugStepIndex: 0,
        debugActiveState: null,
        debugActiveEdge: null,
    };

    function snapshotDigest() {
        return stableStringify(state.working);
    }

    function indexIssues(issues) {
        const byState = {};
        for (const issue of issues || []) {
            const stateName = extractStateFromPointer(issue.path);
            if (stateName) {
                if (!byState[stateName]) {
                    byState[stateName] = [];
                }
                byState[stateName].push(issue);
            }
        }
        return byState;
    }

    return {
        data: state,
        isReadOnly() {
            if (!state.activeRule) {
                return !state.capabilities.change && !state.capabilities.add;
            }
            if (state.activeRule.status !== "draft") {
                return true;
            }
            return !state.capabilities.change;
        },
        isDirty() {
            return snapshotDigest() !== state.savedDigest;
        },
        loadRule(ruleRecord, versions = null) {
            state.activeRule = deepClone(ruleRecord);
            state.revisionToken = ruleRecord.revision_token || "";
            state.working = ensureWorkingSnapshot(ruleRecord);
            state.savedDigest = snapshotDigest();
            if (Array.isArray(versions)) {
                state.versions = deepClone(versions);
            }
            const stateNames = Object.keys(state.working.rule.states || {});
            state.selectedState =
                state.working.rule.initial_state && stateNames.includes(state.working.rule.initial_state)
                    ? state.working.rule.initial_state
                    : stateNames[0] || null;
            state.issues = [];
            state.issuesByState = {};
            state.debugActiveState = null;
            state.debugActiveEdge = null;
        },
        loadNewUnsaved() {
            state.activeRule = null;
            state.revisionToken = "";
            state.working = ensureWorkingSnapshot(null);
            state.savedDigest = snapshotDigest();
            state.versions = [];
            state.selectedState = "start";
            state.issues = [];
            state.issuesByState = {};
            state.lastDryRun = null;
            state.debugStepIndex = 0;
            state.debugActiveState = null;
            state.debugActiveEdge = null;
        },
        markSaved(ruleRecord) {
            state.activeRule = deepClone(ruleRecord);
            state.revisionToken = ruleRecord.revision_token || "";
            state.working = ensureWorkingSnapshot(ruleRecord);
            state.savedDigest = snapshotDigest();
        },
        setIssues(issues) {
            state.issues = Array.isArray(issues) ? deepClone(issues) : [];
            state.issuesByState = indexIssues(state.issues);
        },
        getCandidatePayload() {
            return deepClone({
                rule: state.working.rule,
                context: state.working.context,
                input_schema: state.working.input_schema,
                output_schema: state.working.output_schema,
            });
        },
        collectKnownPaths() {
            const paths = new Set();
            const addProps = (prefix, schema) => {
                if (!schema || typeof schema !== "object") {
                    return;
                }
                const props = schema.properties;
                if (props && typeof props === "object") {
                    for (const [key, sub] of Object.entries(props)) {
                        const path = `${prefix}.${key}`;
                        paths.add(path);
                        if (sub && sub.type === "object") {
                            addProps(path, sub);
                        }
                    }
                }
            };
            addProps("input", state.working.input_schema);
            addProps("output", state.working.output_schema);
            const ctx = state.working.context;
            if (ctx && typeof ctx === "object") {
                for (const key of Object.keys(ctx)) {
                    paths.add(`config.${key}`);
                }
            }
            return Array.from(paths).sort();
        },
    };
}
