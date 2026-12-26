(function () {
    "use strict";

    function setStatus(container, message, isError) {
        const statusEl = container.querySelector(".json-widget__status");
        if (!statusEl) {
            return;
        }
        if (!message) {
            statusEl.textContent = "";
            statusEl.hidden = true;
            statusEl.classList.remove("json-widget__status--error");
            return;
        }
        statusEl.textContent = message;
        statusEl.hidden = false;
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

    async function handleToggleEncryption(container, textarea, button) {
        const toggleUrl = container.getAttribute("data-toggle-url");
        const fieldName = container.getAttribute("data-field-name");
        if (!toggleUrl || !fieldName) {
            setStatus(container, "Save the record before using decrypt/encrypt.", true);
            return;
        }

        const isEncrypted = container.getAttribute("data-encrypted") === "true";
        const action = isEncrypted ? "decrypt" : "encrypt";
        let payloadValue = null;

        if (action === "encrypt") {
            const raw = textarea.value.trim();
            if (!raw) {
                payloadValue = {};
            } else {
                try {
                    payloadValue = JSON.parse(raw);
                } catch (err) {
                    setStatus(container, "Cannot encrypt invalid JSON: " + err.message, true);
                    return;
                }
            }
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

            textarea.value = JSON.stringify(data.value, null, 2);
            const nowEncrypted = data.mode === "encrypted";
            container.setAttribute("data-encrypted", String(nowEncrypted));
            textarea.readOnly = nowEncrypted;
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
        const button = event.target.closest("[data-json-action='toggle-encryption']");
        if (!button) {
            return;
        }
        const container = button.closest(".json-widget--encrypted");
        if (!container) {
            return;
        }
        const textarea = container.querySelector(".json-widget__textarea");
        if (!textarea) {
            return;
        }
        handleToggleEncryption(container, textarea, button);
    });
})();
