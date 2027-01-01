/**
 * Zero-dependency inline SVG workflow graph renderer supporting branches,
 * cycles, self-loops, transition order badges, error markers, and debug highlights.
 */

import { clear } from "./state.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const NODE_W = 168;
const NODE_H = 62;
const COL_GAP = 72;
const ROW_GAP = 54;
const PAD = 38;

function svgEl(tag, attrs = {}, text = null) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) {
        if (value !== null && value !== undefined) {
            node.setAttribute(key, String(value));
        }
    }
    if (text !== null) {
        node.textContent = String(text);
    }
    return node;
}

function computeLayers(states, initialState) {
    const names = Object.keys(states || {});
    if (!names.length) {
        return { positions: {}, width: 420, height: 220 };
    }
    const level = {};
    const queue = [];
    if (initialState && states[initialState]) {
        level[initialState] = 0;
        queue.push(initialState);
    }
    while (queue.length > 0) {
        const current = queue.shift();
        const def = states[current] || {};
        const transitions = Array.isArray(def.transitions) ? def.transitions : [];
        for (const tr of transitions) {
            const target = tr && tr.target;
            if (target && states[target] && level[target] === undefined) {
                level[target] = level[current] + 1;
                queue.push(target);
            }
        }
    }
    for (const name of names) {
        if (level[name] === undefined) {
            level[name] = 0;
        }
    }
    const columns = {};
    for (const name of names) {
        const col = level[name];
        if (!columns[col]) {
            columns[col] = [];
        }
        columns[col].push(name);
    }
    const positions = {};
    let maxCol = 0;
    let maxRows = 1;
    for (const [colStr, colNames] of Object.entries(columns)) {
        const col = Number(colStr);
        maxCol = Math.max(maxCol, col);
        maxRows = Math.max(maxRows, colNames.length);
        colNames.forEach((name, rowIdx) => {
            positions[name] = {
                x: PAD + col * (NODE_W + COL_GAP),
                y: PAD + rowIdx * (NODE_H + ROW_GAP),
            };
        });
    }
    return {
        positions,
        width: Math.max(460, PAD * 2 + (maxCol + 1) * NODE_W + maxCol * COL_GAP),
        height: Math.max(260, PAD * 2 + maxRows * NODE_H + (maxRows - 1) * ROW_GAP + 40),
    };
}

function buildEdgePath(fromPos, toPos, isSelfLoop, isBackEdge, offsetIndex) {
    if (isSelfLoop) {
        const sx = fromPos.x + NODE_W * 0.72;
        const sy = fromPos.y;
        const lx = fromPos.x + NODE_W * 0.28;
        return {
            d: `M ${sx} ${sy} C ${sx + 20} ${sy - 46}, ${lx - 20} ${sy - 46}, ${lx} ${sy}`,
            labelX: fromPos.x + NODE_W / 2,
            labelY: sy - 38,
        };
    }
    if (isBackEdge) {
        const sx = fromPos.x + NODE_W / 2;
        const sy = fromPos.y + NODE_H;
        const tx = toPos.x + NODE_W / 2;
        const ty = toPos.y + NODE_H;
        const arcY = Math.max(sy, ty) + 34 + offsetIndex * 16;
        return {
            d: `M ${sx} ${sy} C ${sx} ${arcY}, ${tx} ${arcY}, ${tx} ${ty}`,
            labelX: (sx + tx) / 2,
            labelY: arcY - 6,
        };
    }
    const sx = fromPos.x + NODE_W;
    const sy = fromPos.y + NODE_H / 2;
    const tx = toPos.x;
    const ty = toPos.y + NODE_H / 2;
    const midX = (sx + tx) / 2 + offsetIndex * 8;
    return {
        d: `M ${sx} ${sy} C ${midX} ${sy}, ${midX} ${ty}, ${tx} ${ty}`,
        labelX: midX,
        labelY: (sy + ty) / 2 - 6 - offsetIndex * 12,
    };
}

export function renderWorkflowGraph(container, options) {
    const {
        rule,
        selectedState,
        issuesByState = {},
        debugActiveState = null,
        debugActiveEdge = null,
        onSelectState,
    } = options;
    clear(container);
    const states = (rule && rule.states && typeof rule.states === "object") ? rule.states : {};
    const names = Object.keys(states);
    if (!names.length) {
        const empty = document.createElement("div");
        empty.className = "re-empty";
        empty.textContent = "No workflow states defined. Click \"+ State\" to begin.";
        container.appendChild(empty);
        return;
    }

    const { positions, width, height } = computeLayers(states, rule.initial_state);
    const svg = svgEl("svg", {
        class: "re-graph-svg",
        viewBox: `0 0 ${width} ${height}`,
        role: "img",
        "aria-label": "Rule workflow graph",
    });

    const defs = svgEl("defs");
    const marker = svgEl("marker", {
        id: "re-arrow",
        viewBox: "0 0 10 10",
        refX: "9",
        refY: "5",
        markerWidth: "6",
        markerHeight: "6",
        orient: "auto-start-reverse",
    });
    marker.appendChild(svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "currentColor" }));
    defs.appendChild(marker);
    svg.appendChild(defs);

    const edgeGroup = svgEl("g", { class: "re-graph-edges" });
    const pairCounts = {};
    for (const sourceName of names) {
        const stateDef = states[sourceName] || {};
        const transitions = Array.isArray(stateDef.transitions) ? stateDef.transitions : [];
        const fromPos = positions[sourceName];
        transitions.forEach((tr, idx) => {
            const targetName = tr && tr.target;
            if (!targetName || !positions[targetName]) {
                return;
            }
            const toPos = positions[targetName];
            const pairKey = `${sourceName}->${targetName}`;
            const offset = pairCounts[pairKey] || 0;
            pairCounts[pairKey] = offset + 1;
            const isSelfLoop = sourceName === targetName;
            const isBackEdge = !isSelfLoop && toPos.x < fromPos.x;
            const geom = buildEdgePath(fromPos, toPos, isSelfLoop, isBackEdge, offset);
            const isDebug =
                debugActiveEdge &&
                debugActiveEdge.from === sourceName &&
                debugActiveEdge.to === targetName;
            edgeGroup.appendChild(
                svgEl("path", {
                    d: geom.d,
                    class: `re-graph-edge${isDebug ? " is-debug-active" : ""}`,
                    "marker-end": "url(#re-arrow)",
                })
            );
            const label = tr.when ? `#${idx + 1} if` : `#${idx + 1} else`;
            edgeGroup.appendChild(
                svgEl(
                    "text",
                    {
                        x: geom.labelX,
                        y: geom.labelY,
                        "text-anchor": "middle",
                        class: "re-graph-edge-label",
                    },
                    label
                )
            );
        });
    }
    svg.appendChild(edgeGroup);

    const nodeGroup = svgEl("g", { class: "re-graph-nodes" });
    for (const name of names) {
        const pos = positions[name];
        const stateDef = states[name] || {};
        const isInitial = name === rule.initial_state;
        const isTerminal = Boolean(stateDef.terminal);
        const isSelected = name === selectedState;
        const errorCount = (issuesByState[name] || []).length;
        const isDebug = name === debugActiveState;
        const ruleCount = Array.isArray(stateDef.rules) ? stateDef.rules.length : 0;

        const classes = ["re-graph-node"];
        if (isInitial) classes.push("is-initial");
        if (isTerminal) classes.push("is-terminal");
        if (isSelected) classes.push("is-selected");
        if (errorCount > 0) classes.push("has-error");
        if (isDebug) classes.push("is-debug-active");

        const g = svgEl("g", {
            class: classes.join(" "),
            transform: `translate(${pos.x}, ${pos.y})`,
            tabindex: "0",
            role: "button",
            "aria-label": `State ${name}${errorCount ? `, ${errorCount} issues` : ""}`,
        });
        g.appendChild(
            svgEl("rect", {
                width: NODE_W,
                height: NODE_H,
                rx: 7,
                ry: 7,
            })
        );
        g.appendChild(
            svgEl("text", { x: 11, y: 24, "font-weight": "600" }, name.slice(0, 20))
        );
        const badges = [];
        if (isInitial) badges.push("START");
        if (isTerminal) badges.push("END");
        badges.push(`${ruleCount}r`);
        if (errorCount) badges.push(`${errorCount}!`);
        g.appendChild(
            svgEl(
                "text",
                { x: 11, y: 44, class: "re-graph-edge-label" },
                badges.join(" · ")
            )
        );
        g.addEventListener("click", () => {
            if (typeof onSelectState === "function") {
                onSelectState(name);
            }
        });
        g.addEventListener("keydown", (evt) => {
            if ((evt.key === "Enter" || evt.key === " ") && typeof onSelectState === "function") {
                evt.preventDefault();
                onSelectState(name);
            }
        });
        nodeGroup.appendChild(g);
    }
    svg.appendChild(nodeGroup);
    container.appendChild(svg);
}
