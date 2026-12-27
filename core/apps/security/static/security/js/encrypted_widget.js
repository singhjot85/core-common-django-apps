(function () {
    "use strict";

    function setStatus(container, message, isError) {
        const statusEl = container.querySelector(".encrypted-widget__status");
        if (!statusEl) {
            return;
        }
        if (!message) {
            statusEl.textContent = "";
            statusEl.hidden = true;
            statusEl.classList.remove("encrypted-widget__status--error", "json-widget__status--error");
            return;
        }
        statusEl.textContent = message;
        statusEl.hidden = false;
        statusEl.classList.toggle("encrypted-widget__status--error", Boolean(isError));
        statusEl.classList.toggle("json-widget__status--error", Boolean(isError));
    }

    function getCookie(name) {
        const prefix = name + "=";
        const cookies = document.cookie ? document.cookie.split(";") : [];
        for (const rawCookie of cookies) {
            const cookie = rawCookie.trim();
            if (cookie.startsWith(prefix)) {
                return decodeURIComponent(cookie.slice(prefix.length));
            }
        }
        return "";
    }

    function readPayloadValue(input, valueType) {
        const raw = input.value;
        if (valueType === "json") {
            const trimmed = raw.trim();
            if (!trimmed) {
                return { ok: true, value: {} };
            }
            try {
                return { ok: true, value: JSON.parse(trimmed) };
            } catch (err) {
                return { ok: false, error: "Cannot encrypt invalid JSON: " + err.message };
            }
        }
        return { ok: true, value: raw === "" ? null : raw };
    }

    function formatDisplayValue(value, valueType) {
        if (value === null || value === undefined) {
            return "";
        }
        if (valueType === "json") {
            return JSON.stringify(value, null, 2);
        }
        return String(value);
    }

    async function handleToggleEncryption(container, input, button) {
        const toggleUrl = container.getAttribute("data-toggle-url");
        const fieldName = container.getAttribute("data-field-name");
        const valueType = container.getAttribute("data-value-type") || "text";
        if (!toggleUrl || !fieldName) {
            setStatus(container, "Save the record before using decrypt/encrypt.", true);
            return;
        }

        const isEncrypted = container.getAttribute("data-encrypted") === "true";
        const action = isEncrypted ? "decrypt" : "encrypt";
        let payloadValue = null;

        if (action === "encrypt") {
            const parsed = readPayloadValue(input, valueType);
            if (!parsed.ok) {
                setStatus(container, parsed.error, true);
                return;
            }
            payloadValue = parsed.value;
        }

        button.disabled = true;
        setStatus(container, action === "decrypt" ? "Decrypting..." : "Encrypting...", false);

        try {
            const response = await fetch(toggleUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCookie("csrftoken"),
                },
                body: JSON.stringify({
                    action: action,
                    field: fieldName,
                    value: payloadValue,
                }),
            });

            const data = await response.json();
            if (!response.ok) {
                setStatus(container, data.error || "Operation failed.", true);
                return;
            }

            const nowEncrypted = data.mode === "encrypted";
            if (valueType === "date") {
                input.type = nowEncrypted ? "text" : "date";
            }
            input.value = formatDisplayValue(data.value, valueType);
            container.setAttribute("data-encrypted", String(nowEncrypted));
            input.readOnly = nowEncrypted;
            button.textContent = nowEncrypted ? "Decrypt" : "Encrypt";
            setStatus(
                container,
                nowEncrypted ? "Encrypted." : "Decrypted (not saved until you save the form).",
                false
            );
        } catch (err) {
            setStatus(container, "Request failed: " + err.message, true);
        } finally {
            button.disabled = false;
        }
    }

    document.addEventListener("click", function (event) {
        const button = event.target.closest("[data-encrypted-action='toggle-encryption']");
        if (!button) {
            return;
        }
        const container = button.closest(".encrypted-widget");
        if (!container) {
            return;
        }
        const input = container.querySelector(".encrypted-widget__input");
        if (!input) {
            return;
        }
        handleToggleEncryption(container, input, button);
    });
})();
