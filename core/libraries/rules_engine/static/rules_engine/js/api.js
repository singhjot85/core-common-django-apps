/**
 * CSRF-safe fetch client with typed error normalization and double-submit guards.
 */

export class ApiError extends Error {
    constructor(message, { status = 0, code = "network_error", issues = [], details = null, trace = null, traceTruncated = false, counters = null } = {}) {
        super(message);
        this.name = "ApiError";
        this.status = status;
        this.code = code;
        this.issues = Array.isArray(issues) ? issues : [];
        this.details = details;
        this.trace = trace;
        this.traceTruncated = Boolean(traceTruncated);
        this.counters = counters;
    }
}

function getCookie(name) {
    const prefix = `${name}=`;
    const parts = document.cookie ? document.cookie.split(";") : [];
    for (const part of parts) {
        const trimmed = part.trim();
        if (trimmed.startsWith(prefix)) {
            return decodeURIComponent(trimmed.slice(prefix.length));
        }
    }
    return "";
}

export function getCsrfToken() {
    const input = document.querySelector("#re-workbench-root input[name='csrfmiddlewaretoken']");
    if (input && input.value) {
        return input.value;
    }
    return getCookie("csrftoken");
}

function normalizeErrorResponse(status, payload) {
    const err = payload && typeof payload.error === "object" ? payload.error : {};
    return new ApiError(err.message || `Request failed (${status}).`, {
        status,
        code: err.code || `http_${status}`,
        issues: err.issues || [],
        details: err.details || null,
        trace: Object.prototype.hasOwnProperty.call(err, "trace") ? err.trace : null,
        traceTruncated: Boolean(err.trace_truncated),
        counters: err.counters || null,
    });
}

export function createApiClient(urls) {
    const inFlight = new Set();

    async function request(url, { method = "GET", body = undefined, guardKey = null } = {}) {
        if (guardKey && inFlight.has(guardKey)) {
            throw new ApiError("A request for this action is already in progress.", {
                code: "request_in_flight",
            });
        }
        if (guardKey) {
            inFlight.add(guardKey);
        }
        const headers = { Accept: "application/json" };
        const options = {
            method,
            credentials: "same-origin",
            headers,
        };
        if (method !== "GET" && method !== "HEAD") {
            headers["X-CSRFToken"] = getCsrfToken();
            headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body === undefined ? {} : body);
        }
        try {
            const response = await fetch(url, options);
            let data = null;
            try {
                data = await response.json();
            } catch {
                data = null;
            }
            if (!response.ok || (data && data.ok === false)) {
                throw normalizeErrorResponse(response.status, data);
            }
            return data || {};
        } finally {
            if (guardKey) {
                inFlight.delete(guardKey);
            }
        }
    }

    function ruleUrl(ruleId, action = "") {
        const base = `${urls.ruleBase}${encodeURIComponent(ruleId)}/`;
        return action ? `${base}${action}/` : base;
    }

    return {
        getMetadata() {
            return request(urls.metadata);
        },
        listRules({ q = "", status = "", includeRemoved = false } = {}) {
            const params = new URLSearchParams();
            if (q) params.set("q", q);
            if (status) params.set("status", status);
            if (includeRemoved) params.set("include_removed", "1");
            const qs = params.toString();
            return request(qs ? `${urls.rules}?${qs}` : urls.rules);
        },
        getRule(ruleId) {
            return request(ruleUrl(ruleId));
        },
        createDraft(payload) {
            return request(urls.create, { method: "POST", body: payload, guardKey: "create" });
        },
        cloneRule(ruleId, payload = {}) {
            return request(ruleUrl(ruleId, "clone"), {
                method: "POST",
                body: payload,
                guardKey: `clone:${ruleId}`,
            });
        },
        saveRule(ruleId, payload) {
            return request(ruleUrl(ruleId, "save"), {
                method: "POST",
                body: payload,
                guardKey: `save:${ruleId}`,
            });
        },
        validateRule(ruleId, candidate = null) {
            return request(ruleUrl(ruleId, "validate"), {
                method: "POST",
                body: candidate ? { candidate } : {},
                guardKey: `validate:${ruleId}`,
            });
        },
        validateCandidate(candidate) {
            return request(urls.validateCandidate, {
                method: "POST",
                body: { candidate },
                guardKey: "validate:candidate",
            });
        },
        publishRule(ruleId, revisionToken) {
            return request(ruleUrl(ruleId, "publish"), {
                method: "POST",
                body: { revision_token: revisionToken },
                guardKey: `publish:${ruleId}`,
            });
        },
        retireRule(ruleId, revisionToken) {
            return request(ruleUrl(ruleId, "retire"), {
                method: "POST",
                body: { revision_token: revisionToken },
                guardKey: `retire:${ruleId}`,
            });
        },
        dryRunRule(ruleId, body) {
            return request(ruleUrl(ruleId, "dry-run"), {
                method: "POST",
                body,
                guardKey: `dry-run:${ruleId}`,
            });
        },
        dryRunCandidate(body) {
            return request(urls.dryRunCandidate, {
                method: "POST",
                body,
                guardKey: "dry-run:candidate",
            });
        },
    };
}
