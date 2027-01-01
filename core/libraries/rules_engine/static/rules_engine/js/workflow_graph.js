/**
 * Interactive dot-grid workflow canvas controller:
 * - Pan by dragging the canvas background
 * - Zoom with toolbar controls or Ctrl/Meta+wheel
 * - Draggable HTML state node cards with ephemeral layout coordinates
 *   (coordinates are NEVER written into the canonical rule DSL)
 * - SVG curved edge layer supporting branches, multi-state cycles, self-loops,
 *   transition order badges, and debug-active highlighting.
 */

import { clear, el } from "./state.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const NODE_W = 204;
const NODE_H = 88;
const COL_GAP = 104;
const ROW_GAP = 64;
const START_X = 320;
const START_Y = 160;
const MIN_ZOOM = 0.35;
const MAX_ZOOM = 2.0;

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

function buildEdgeGeom(fromPos, toPos, isSelfLoop, isBackEdge, offsetIdx) {
    if (isSelfLoop) {
        const sx = fromPos.x + NODE_W * 0.72;
        const sy = fromPos.y;
        const lx = fromPos.x + NODE_W * 0.28;
        const top = sy - 58 - offsetIdx * 18;
        return {
            d: `M ${sx} ${sy} C ${sx + 28} ${top}, ${lx - 28} ${top}, ${lx} ${sy}`,
            labelX: fromPos.x + NODE_W / 2,
            labelY: top + 10,
        };
    }
    if (isBackEdge) {
        const sx = fromPos.x + NODE_W / 2;
        const sy = fromPos.y + NODE_H;
        const tx = toPos.x + NODE_W / 2;
        const ty = toPos.y + NODE_H;
        const arcY = Math.max(sy, ty) + 52 + offsetIdx * 20;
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
    const spread = Math.max(60, Math.abs(tx - sx) * 0.45);
    const bump = (offsetIdx % 2 === 0 ? -1 : 1) * Math.ceil(offsetIdx / 2) * 26;
    return {
        d: `M ${sx} ${sy} C ${sx + spread} ${sy + bump}, ${tx - spread} ${ty + bump}, ${tx} ${ty}`,
        labelX: (sx + tx) / 2,
        labelY: (sy + ty) / 2 + bump - 8,
    };
}

export function createWorkflowCanvas({ stageEl, worldEl, edgesEl, nodesEl, zoomPctEl, onSelectState }) {
    const positions = new Map();
    let panX = 0;
    let panY = 0;
    let zoom = 1;
    let lastRender = null;
    let panState = null;

    function applyTransform() {
        worldEl.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
        if (zoomPctEl) {
            zoomPctEl.textContent = `${Math.round(zoom * 100)}%`;
        }
    }

    function autoPlaceMissing(states, initialState) {
        const names = Object.keys(states || {});
        const validSet = new Set(names);
        for (const key of Array.from(positions.keys())) {
            if (!validSet.has(key)) {
                positions.delete(key);
            }
        }
        const missing = names.filter((n) => !positions.has(n));
        if (!missing.length) {
            return;
        }
        const level = {};
        const queue = [];
        if (initialState && states[initialState]) {
            level[initialState] = 0;
            queue.push(initialState);
        }
        while (queue.length) {
            const cur = queue.shift();
            const trs = Array.isArray((states[cur] || {}).transitions) ? states[cur].transitions : [];
            for (const tr of trs) {
                const target = tr && tr.target;
                if (target && states[target] && level[target] === undefined) {
                    level[target] = level[cur] + 1;
                    queue.push(target);
                }
            }
        }
        let maxKnownCol = 0;
        for (const col of Object.values(level)) {
            if (col > maxKnownCol) maxKnownCol = col;
        }
        const colRows = {};
        for (const name of names) {
            const col = level[name] !== undefined ? level[name] : maxKnownCol + 1;
            if (!colRows[col]) colRows[col] = [];
            colRows[col].push(name);
        }
        for (const [colStr, colNames] of Object.entries(colRows)) {
            const col = Number(colStr);
            colNames.forEach((name, rowIdx) => {
                if (!positions.has(name)) {
                    positions.set(name, {
                        x: START_X + col * (NODE_W + COL_GAP),
                        y: START_Y + rowIdx * (NODE_H + ROW_GAP),
                    });
                }
            });
        }
    }

    function drawEdges(rule, debugActiveEdge) {
        clear(edgesEl);
        const defs = svgEl("defs");
        const marker = svgEl("marker", {
            id: "re-edge-arrow",
            viewBox: "0 0 10 10",
            refX: "9",
            refY: "5",
            markerWidth: "6",
            markerHeight: "6",
            orient: "auto-start-reverse",
        });
        marker.appendChild(svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#6f8f9f" }));
        defs.appendChild(marker);

        const activeMarker = svgEl("marker", {
            id: "re-edge-arrow-active",
            viewBox: "0 0 10 10",
            refX: "9",
            refY: "5",
            markerWidth: "6",
            markerHeight: "6",
            orient: "auto-start-reverse",
        });
        activeMarker.appendChild(svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#e5c27c" }));
        defs.appendChild(activeMarker);
        edgesEl.appendChild(defs);

        const states = (rule && rule.states) || {};
        const pairCounts = {};
        for (const sourceName of Object.keys(states)) {
            const fromPos = positions.get(sourceName);
            if (!fromPos) continue;
            const trs = Array.isArray((states[sourceName] || {}).transitions) ? states[sourceName].transitions : [];
            trs.forEach((tr, idx) => {
                const targetName = tr && tr.target;
                const toPos = targetName ? positions.get(targetName) : null;
                if (!toPos) return;
                const pairKey = `${sourceName}->${targetName}`;
                const offset = pairCounts[pairKey] || 0;
                pairCounts[pairKey] = offset + 1;
                const isSelfLoop = sourceName === targetName;
                const isBackEdge = !isSelfLoop && toPos.x < fromPos.x;
                const geom = buildEdgeGeom(fromPos, toPos, isSelfLoop, isBackEdge, offset);
                const isDebug =
                    debugActiveEdge && debugActiveEdge.from === sourceName && debugActiveEdge.to === targetName;
                edgesEl.appendChild(
                    svgEl("path", {
                        d: geom.d,
                        class: `re-edge-path${isDebug ? " is-debug-active" : ""}`,
                        "marker-end": isDebug ? "url(#re-edge-arrow-active)" : "url(#re-edge-arrow)",
                    })
                );
                const label = tr.when !== undefined && tr.when !== true ? `#${idx + 1} if` : `#${idx + 1} next`;
                const badgeW = label.length * 6.5 + 12;
                edgesEl.appendChild(
                    svgEl("rect", {
                        x: geom.labelX - badgeW / 2,
                        y: geom.labelY - 9,
                        width: badgeW,
                        height: 16,
                        rx: 8,
                        class: "re-edge-label-bg",
                    })
                );
                edgesEl.appendChild(
                    svgEl(
                        "text",
                        {
                            x: geom.labelX,
                            y: geom.labelY + 2,
                            "text-anchor": "middle",
                            class: "re-edge-label",
                        },
                        label
                    )
                );
            });
        }
    }

    function makeNodeElement(name, def, opts) {
        const { isInitial, isSelected, errorCount, isDebug, rule } = opts;
        const pos = positions.get(name) || { x: START_X, y: START_Y };
        const isTerminal = Boolean(def.terminal);
        const rulesCount = Array.isArray(def.rules) ? def.rules.length : 0;
        const trCount = Array.isArray(def.transitions) ? def.transitions.length : 0;
        const classes = ["re-node"];
        if (isTerminal) classes.push("is-terminal");
        if (isSelected) classes.push("is-active");
        if (errorCount > 0) classes.push("has-error");
        if (isDebug) classes.push("is-debug-active");

        const markerText = isInitial && isTerminal ? "Initial · Terminal" : isInitial ? "Initial" : isTerminal ? "Terminal" : "";
        const nodeEl = el(
            "button",
            {
                type: "button",
                className: classes.join(" "),
                style: `left:${pos.x}px;top:${pos.y}px;`,
                "aria-label": `State ${name}${errorCount ? `, ${errorCount} issues` : ""}`,
            },
            markerText ? el("span", { className: "re-node-marker", textContent: markerText }) : null,
            errorCount > 0 ? el("span", { className: "re-node-error-badge", textContent: `${errorCount}!` }) : null,
            el("span", { className: "re-node-title", textContent: def.label || name }),
            el("span", { className: "re-node-id", textContent: name }),
            el("span", {
                className: "re-node-meta",
                textContent: `${rulesCount} ${rulesCount === 1 ? "rule" : "rules"} · ${trCount} ${trCount === 1 ? "transition" : "transitions"}`,
            })
        );

        let drag = null;
        nodeEl.addEventListener("pointerdown", (evt) => {
            if (evt.button !== 0) return;
            evt.stopPropagation();
            nodeEl.setPointerCapture(evt.pointerId);
            const cur = positions.get(name) || { x: START_X, y: START_Y };
            drag = {
                pointerId: evt.pointerId,
                startClientX: evt.clientX,
                startClientY: evt.clientY,
                origX: cur.x,
                origY: cur.y,
                moved: false,
            };
        });
        nodeEl.addEventListener("pointermove", (evt) => {
            if (!drag || evt.pointerId !== drag.pointerId) return;
            const dx = (evt.clientX - drag.startClientX) / zoom;
            const dy = (evt.clientY - drag.startClientY) / zoom;
            if (!drag.moved && Math.hypot(dx, dy) > 4) {
                drag.moved = true;
                nodeEl.classList.add("is-dragging");
            }
            if (drag.moved) {
                const nextPos = {
                    x: Math.max(16, Math.round(drag.origX + dx)),
                    y: Math.max(24, Math.round(drag.origY + dy)),
                };
                positions.set(name, nextPos);
                nodeEl.style.left = `${nextPos.x}px`;
                nodeEl.style.top = `${nextPos.y}px`;
                drawEdges(rule, lastRender ? lastRender.debugActiveEdge : null);
            }
        });
        nodeEl.addEventListener("pointerup", (evt) => {
            if (!drag || evt.pointerId !== drag.pointerId) return;
            const wasClick = !drag.moved;
            nodeEl.classList.remove("is-dragging");
            drag = null;
            if (wasClick && typeof onSelectState === "function") {
                onSelectState(name);
            }
        });
        nodeEl.addEventListener("pointercancel", () => {
            nodeEl.classList.remove("is-dragging");
            drag = null;
        });

        return nodeEl;
    }

    function setZoom(nextZoom) {
        zoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Number(nextZoom) || 1));
        applyTransform();
    }

    function fitView() {
        const rect = stageEl.getBoundingClientRect();
        if (!positions.size || rect.width < 10 || rect.height < 10) {
            panX = 0;
            panY = 0;
            setZoom(1);
            return;
        }
        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        for (const p of positions.values()) {
            minX = Math.min(minX, p.x);
            minY = Math.min(minY, p.y);
            maxX = Math.max(maxX, p.x + NODE_W);
            maxY = Math.max(maxY, p.y + NODE_H);
        }
        const bw = Math.max(1, maxX - minX + 120);
        const bh = Math.max(1, maxY - minY + 120);
        const availW = Math.max(200, rect.width - 140);
        const availH = Math.max(200, rect.height - 100);
        zoom = Math.max(MIN_ZOOM, Math.min(1.15, Math.min(availW / bw, availH / bh)));
        const cx = (minX + maxX) / 2;
        const cy = (minY + maxY) / 2;
        panX = Math.round(rect.width / 2 - cx * zoom);
        panY = Math.round(rect.height / 2 - cy * zoom);
        applyTransform();
    }

    function render(options) {
        lastRender = options;
        const { rule, selectedState, issuesByState = {}, debugActiveState = null, debugActiveEdge = null } = options;
        const states = (rule && rule.states && typeof rule.states === "object") ? rule.states : {};
        autoPlaceMissing(states, rule ? rule.initial_state : null);
        clear(nodesEl);
        for (const name of Object.keys(states)) {
            nodesEl.appendChild(
                makeNodeElement(name, states[name] || {}, {
                    isInitial: Boolean(rule && name === rule.initial_state),
                    isSelected: name === selectedState,
                    errorCount: (issuesByState[name] || []).length,
                    isDebug: name === debugActiveState,
                    rule,
                })
            );
        }
        drawEdges(rule, debugActiveEdge);
        applyTransform();
    }

    // Background canvas pan
    stageEl.addEventListener("pointerdown", (evt) => {
        if (evt.button !== 0) return;
        if (evt.target.closest(".re-floating, .re-zoom, .re-node")) return;
        stageEl.setPointerCapture(evt.pointerId);
        stageEl.classList.add("is-panning");
        panState = {
            pointerId: evt.pointerId,
            startX: evt.clientX,
            startY: evt.clientY,
            origPanX: panX,
            origPanY: panY,
        };
    });
    stageEl.addEventListener("pointermove", (evt) => {
        if (!panState || evt.pointerId !== panState.pointerId) return;
        panX = Math.round(panState.origPanX + (evt.clientX - panState.startX));
        panY = Math.round(panState.origPanY + (evt.clientY - panState.startY));
        applyTransform();
    });
    stageEl.addEventListener("pointerup", (evt) => {
        if (!panState || evt.pointerId !== panState.pointerId) return;
        stageEl.classList.remove("is-panning");
        panState = null;
    });
    stageEl.addEventListener("pointercancel", () => {
        stageEl.classList.remove("is-panning");
        panState = null;
    });
    stageEl.addEventListener(
        "wheel",
        (evt) => {
            if (evt.target.closest(".re-floating")) return;
            evt.preventDefault();
            const delta = evt.deltaY < 0 ? 0.08 : -0.08;
            setZoom(zoom + delta);
        },
        { passive: false }
    );

    return {
        render,
        fitView,
        setZoom,
        zoomBy(delta) {
            setZoom(zoom + delta);
        },
        resetLayout() {
            positions.clear();
            if (lastRender) {
                render(lastRender);
                fitView();
            }
        },
    };
}
