document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-copy-settings-key]");
    if (!button || !navigator.clipboard) {
        return;
    }
    const key = button.getAttribute("data-copy-settings-key");
    if (!key) {
        return;
    }
    navigator.clipboard.writeText(key).then(() => {
        const originalText = button.textContent;
        button.textContent = "Copied";
        window.setTimeout(() => {
            button.textContent = originalText;
        }, 1200);
    });
});
