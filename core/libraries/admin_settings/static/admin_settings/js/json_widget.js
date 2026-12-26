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

    function handleFormat(container, textarea) {
        const raw = textarea.value.trim();
        if (!raw) {
            setStatus(container, "", false);
            return;
        }
        try {
            const parsed = JSON.parse(raw);
            textarea.value = JSON.stringify(parsed, null, 2);
            setStatus(container, "", false);
        } catch (err) {
            setStatus(container, "Invalid JSON: " + err.message, true);
        }
    }

    function handleWrap(container, textarea, button) {
        const wrapped = container.getAttribute("data-wrapped") === "true";
        const nextWrapped = !wrapped;
        container.setAttribute("data-wrapped", String(nextWrapped));
        textarea.setAttribute("wrap", nextWrapped ? "soft" : "off");
        button.textContent = nextWrapped ? "Unwrap" : "Wrap";
    }

    document.addEventListener("click", function (event) {
        const button = event.target.closest("[data-json-action]");
        if (!button) {
            return;
        }
        const container = button.closest(".json-widget");
        if (!container) {
            return;
        }
        const textarea = container.querySelector(".json-widget__textarea");
        if (!textarea) {
            return;
        }

        const action = button.getAttribute("data-json-action");
        if (action === "format") {
            handleFormat(container, textarea);
        } else if (action === "wrap") {
            handleWrap(container, textarea, button);
        }
    });
})();
