(function () {
    "use strict";

    var root = document.getElementById("fixture-management-root");
    if (!root) {
        return;
    }

    var endpoint = root.dataset.endpoint;
    var csrfToken = root.dataset.csrfToken;
    var loadSelectedBtn = document.getElementById("load-selected-btn");
    var loadSelectedLabel = document.getElementById("load-selected-label");
    var statusBanner = document.getElementById("fixture-status-banner");
    var statusText = document.getElementById("fixture-status-text");
    var dismissBtn = document.getElementById("dismiss-status-btn");

    var checkboxes = Array.prototype.slice.call(
        root.querySelectorAll(".fm-checkbox")
    );
    var selectAllBoxes = Array.prototype.slice.call(
        root.querySelectorAll(".fm-select-all")
    );

    function showStatus(message, isError) {
        if (!statusBanner || !statusText) {
            return;
        }
        statusText.textContent = message;
        statusBanner.classList.remove("fm-status-info", "fm-status-success", "fm-status-error");
        statusBanner.classList.add(isError ? "fm-status-error" : "fm-status-success");
        statusBanner.hidden = false;
    }

    function updateSelectionState() {
        var checkedCount = checkboxes.filter(function (cb) {
            return cb.checked;
        }).length;

        if (loadSelectedLabel) {
            loadSelectedLabel.textContent =
                checkedCount > 0
                    ? "Load Selected (" + checkedCount + ")"
                    : "Load Selected";
        }
        if (loadSelectedBtn) {
            loadSelectedBtn.disabled = checkedCount === 0;
        }

        selectAllBoxes.forEach(function (selectAll) {
            var section = selectAll.dataset.section;
            var sectionBoxes = checkboxes.filter(function (cb) {
                return cb.dataset.section === section;
            });
            var sectionChecked = sectionBoxes.filter(function (cb) {
                return cb.checked;
            }).length;

            selectAll.disabled = sectionBoxes.length === 0;
            selectAll.checked =
                sectionBoxes.length > 0 && sectionChecked === sectionBoxes.length;
            selectAll.indeterminate =
                sectionChecked > 0 && sectionChecked < sectionBoxes.length;
        });
    }

    function rowToPayload(row) {
        var select = row.querySelector(".fm-source-select");
        return {
            category: row.dataset.category,
            key: row.dataset.key,
            source: select ? select.value : "",
        };
    }

    function setLoadingState(loading, triggerBtn) {
        if (loadSelectedBtn) {
            loadSelectedBtn.disabled = loading || checkboxes.every(function (cb) {
                return !cb.checked;
            });
        }
        if (triggerBtn) {
            triggerBtn.disabled = loading;
        }
    }

    function loadItems(items, triggerBtn) {
        setLoadingState(true, triggerBtn);
        fetch(endpoint, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken,
            },
            body: JSON.stringify({ items: items }),
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                });
            })
            .then(function (result) {
                if (!result.ok || result.data.status !== "ok") {
                    showStatus(
                        (result.data && result.data.message) ||
                            "Failed to load selected file(s).",
                        true
                    );
                    return;
                }
                showStatus(result.data.message, false);
            })
            .catch(function () {
                showStatus("Network error while loading fixture file(s).", true);
            })
            .finally(function () {
                setLoadingState(false, triggerBtn);
                updateSelectionState();
            });
    }

    selectAllBoxes.forEach(function (selectAll) {
        selectAll.addEventListener("change", function () {
            var section = selectAll.dataset.section;
            checkboxes.forEach(function (cb) {
                if (cb.dataset.section === section) {
                    cb.checked = selectAll.checked;
                }
            });
            updateSelectionState();
        });
    });

    checkboxes.forEach(function (cb) {
        cb.addEventListener("change", updateSelectionState);
    });

    if (dismissBtn && statusBanner) {
        dismissBtn.addEventListener("click", function () {
            statusBanner.hidden = true;
        });
    }

    root.querySelectorAll(".fm-source-select").forEach(function (select) {
        select.addEventListener("change", function () {
            var row = select.closest(".fm-row");
            if (!row) {
                return;
            }
            var chip = row.querySelector(".fm-source-chip");
            var selectedOption = select.options[select.selectedIndex];
            if (!chip || !selectedOption) {
                return;
            }
            var origin = selectedOption.dataset.origin || "";
            chip.classList.remove("fm-chip-core", "fm-chip-host", "fm-chip-neutral");
            if (origin === "core") {
                chip.textContent = "Core";
                chip.classList.add("fm-chip-core");
            } else if (origin === "host-repo") {
                chip.textContent = "Host";
                chip.classList.add("fm-chip-host");
            } else {
                chip.textContent = origin;
                chip.classList.add("fm-chip-neutral");
            }
        });
    });

    root.querySelectorAll("[data-load-single]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            var row = btn.closest(".fm-row");
            if (!row) {
                return;
            }
            loadItems([rowToPayload(row)], btn);
        });
    });

    if (loadSelectedBtn) {
        loadSelectedBtn.addEventListener("click", function () {
            var items = checkboxes
                .filter(function (cb) {
                    return cb.checked;
                })
                .map(function (cb) {
                    return rowToPayload(cb.closest(".fm-row"));
                });
            if (items.length === 0) {
                return;
            }
            loadItems(items, loadSelectedBtn);
        });
    }

    updateSelectionState();
})();
