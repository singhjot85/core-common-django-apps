/**
 * Auth View Controller
 * Handles method switching (Password / Email OTP / Phone OTP), Sign In / Sign Up mode,
 * 6-digit OTP micro-component UX, hero image fallback, and API form submission.
 */

(function () {
  "use strict";

  function getCsrfToken(form) {
    const input = form ? form.querySelector('input[name="csrfmiddlewaretoken"]') : null;
    if (input && input.value) {
      return input.value;
    }
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function extractErrorMessage(payload, fallback) {
    if (!payload) {
      return fallback;
    }
    if (typeof payload.detail === "string") {
      return payload.detail;
    }
    if (typeof payload.message === "string") {
      return payload.message;
    }
    if (Array.isArray(payload.non_field_errors) && payload.non_field_errors.length) {
      return String(payload.non_field_errors[0]);
    }
    for (const key of Object.keys(payload)) {
      const val = payload[key];
      if (Array.isArray(val) && val.length) {
        return String(val[0]);
      }
      if (typeof val === "string") {
        return val;
      }
    }
    return fallback;
  }

  function initOtpWidget(widget, onResend) {
    if (!widget) {
      return { getCode: () => "", startCountdown: () => {} };
    }
    const boxes = Array.from(widget.querySelectorAll("[data-otp-box]"));
    const hiddenInput = widget.querySelector("[data-otp-value]");
    const resendBtn = widget.querySelector("[data-otp-resend]");
    let timer = null;

    function syncValue() {
      const code = boxes.map((box) => box.value).join("");
      if (hiddenInput) {
        hiddenInput.value = code;
      }
      return code;
    }

    function startCountdown(durationSeconds) {
      if (!resendBtn) {
        return;
      }
      if (timer) {
        clearInterval(timer);
      }
      let remaining = durationSeconds || 30;
      const resendLabel = resendBtn.dataset.resendLabel || "Resend code";
      const countdownPrefix = resendBtn.dataset.countdownPrefix || "Resend code in";
      resendBtn.disabled = true;
      resendBtn.textContent = `${countdownPrefix} ${remaining}s`;

      timer = setInterval(() => {
        remaining -= 1;
        if (remaining > 0) {
          resendBtn.textContent = `${countdownPrefix} ${remaining}s`;
        } else {
          clearInterval(timer);
          timer = null;
          resendBtn.disabled = false;
          resendBtn.textContent = resendLabel;
        }
      }, 1000);
    }

    boxes.forEach((box, idx) => {
      box.addEventListener("input", (event) => {
        const cleaned = event.target.value.replace(/\D/g, "");
        event.target.value = cleaned.slice(-1);
        syncValue();
        if (event.target.value && idx < boxes.length - 1) {
          boxes[idx + 1].focus();
        }
      });

      box.addEventListener("keydown", (event) => {
        if (event.key === "Backspace" && !event.target.value && idx > 0) {
          boxes[idx - 1].focus();
        }
      });

      box.addEventListener("paste", (event) => {
        const pasted = (event.clipboardData || window.clipboardData)
          .getData("text")
          .replace(/\D/g, "");
        if (!pasted) {
          return;
        }
        event.preventDefault();
        pasted
          .slice(0, boxes.length)
          .split("")
          .forEach((digit, offset) => {
            if (boxes[offset]) {
              boxes[offset].value = digit;
            }
          });
        syncValue();
        const focusIdx = Math.min(pasted.length, boxes.length - 1);
        if (boxes[focusIdx]) {
          boxes[focusIdx].focus();
        }
      });
    });

    if (resendBtn) {
      resendBtn.addEventListener("click", () => {
        if (!resendBtn.disabled && typeof onResend === "function") {
          onResend(startCountdown);
        }
      });
    }

    return {
      getCode: syncValue,
      focusFirst: () => boxes[0] && boxes[0].focus(),
      startCountdown,
    };
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("auth-gateway");
    if (!root) {
      return;
    }

    // Graceful hero image error fallback
    const heroImg = document.querySelector("[data-hero-image]");
    if (heroImg) {
      heroImg.addEventListener("error", () => {
        heroImg.classList.add("is-hidden");
      });
    }

    const alertBox = root.querySelector("[data-auth-alert]");
    const headingEl = root.querySelector("[data-auth-heading]");
    const subtitleEl = root.querySelector("[data-auth-subtitle]");
    const methodTabs = Array.from(root.querySelectorAll("[data-auth-method]"));
    const modeTabs = Array.from(root.querySelectorAll("[data-auth-tab]"));
    const cards = Array.from(root.querySelectorAll("[data-auth-card]"));

    let currentMethod = root.dataset.initialMethod || "password";
    if (currentMethod === "otp") {
      currentMethod = "email-otp";
    }
    let currentMode = root.dataset.initialTab || "signin";

    function showAlert(message, type) {
      if (!alertBox) {
        return;
      }
      alertBox.textContent = message;
      alertBox.classList.remove("is-hidden", "ui-alert-error", "ui-alert-success");
      alertBox.classList.add(type === "success" ? "ui-alert-success" : "ui-alert-error");
    }

    function clearAlert() {
      if (!alertBox) {
        return;
      }
      alertBox.classList.add("is-hidden");
      alertBox.textContent = "";
    }

    function updateUiState() {
      clearAlert();

      methodTabs.forEach((tab) => {
        const active = tab.dataset.authMethod === currentMethod;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
      });

      modeTabs.forEach((tab) => {
        const active = tab.dataset.authTab === currentMode;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
      });

      cards.forEach((card) => {
        const isMatch = card.dataset.authCard === currentMethod;
        card.classList.toggle("is-hidden", !isMatch);
        if (!isMatch) {
          return;
        }

        const signupFields = card.querySelectorAll("[data-signup-only]");
        signupFields.forEach((el) => {
          const hide = currentMode !== "signup";
          el.classList.toggle("is-hidden", hide);
          el.querySelectorAll("input, select, textarea").forEach((inp) => {
            inp.disabled = hide;
          });
        });

        const signinFields = card.querySelectorAll("[data-signin-only]");
        signinFields.forEach((el) => {
          const hide = currentMode !== "signin";
          el.classList.toggle("is-hidden", hide);
          el.querySelectorAll("input, select, textarea").forEach((inp) => {
            inp.disabled = hide;
          });
        });

        const submitText = card.querySelector("[data-submit-text]");
        if (submitText) {
          submitText.textContent =
            currentMode === "signup"
              ? submitText.dataset.signupLabel || "Create Account"
              : submitText.dataset.signinLabel || "Sign In";
        }

        if (headingEl) {
          headingEl.textContent =
            currentMode === "signup"
              ? card.dataset.signupHeading || "Create Account"
              : card.dataset.signinHeading || "Sign In";
        }
        if (subtitleEl) {
          subtitleEl.textContent =
            currentMode === "signup"
              ? card.dataset.signupSubtitle || ""
              : card.dataset.signinSubtitle || "";
        }
      });
    }

    methodTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        currentMethod = tab.dataset.authMethod;
        updateUiState();
      });
    });

    modeTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        currentMode = tab.dataset.authTab;
        updateUiState();
      });
    });

    async function postJson(url, payload, form) {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(form),
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(extractErrorMessage(data, "Request failed. Please try again."));
      }
      return data;
    }

    function handleAuthSuccess(data) {
      const target = (data && data.redirect_url) || root.dataset.redirectUrl || "/";
      window.location.assign(target);
    }

    // Password card submission
    const passwordCard = root.querySelector('[data-auth-card="password"]');
    if (passwordCard) {
      passwordCard.addEventListener("submit", async (event) => {
        event.preventDefault();
        clearAlert();
        const url =
          currentMode === "signup"
            ? passwordCard.dataset.signupAction
            : passwordCard.dataset.signinAction;
        const formData = new FormData(passwordCard);
        const payload = Object.fromEntries(formData.entries());
        delete payload.csrfmiddlewaretoken;
        try {
          const data = await postJson(url, payload, passwordCard);
          handleAuthSuccess(data);
        } catch (err) {
          showAlert(err.message, "error");
        }
      });
    }

    // Email & Phone OTP card wiring
    ["email-otp", "phone-otp"].forEach((cardName) => {
      const card = root.querySelector(`[data-auth-card="${cardName}"]`);
      if (!card) {
        return;
      }
      const contactInput = card.querySelector("[data-otp-contact]");
      const sendBtn = card.querySelector("[data-otp-send]");
      const otpWidget = initOtpWidget(card.querySelector("[data-otp-widget]"), async (startCountdown) => {
        await triggerSend(startCountdown);
      });

      async function triggerSend(startCountdown) {
        clearAlert();
        if (!contactInput || !contactInput.value.trim()) {
          showAlert("Please enter your contact details first.", "error");
          return;
        }
        const fieldName = contactInput.name;
        const sendUrl = card.dataset.otpSendAction;
        try {
          await postJson(
            sendUrl,
            {
              [fieldName]: contactInput.value.trim(),
              purpose: currentMode === "signup" ? "signup" : "login",
            },
            card
          );
          showAlert(card.dataset.otpSentMessage || "Verification code sent.", "success");
          if (typeof startCountdown === "function") {
            startCountdown(30);
          } else {
            otpWidget.startCountdown(30);
          }
          otpWidget.focusFirst();
        } catch (err) {
          showAlert(err.message, "error");
        }
      }

      if (sendBtn) {
        sendBtn.addEventListener("click", () => triggerSend());
      }

      card.addEventListener("submit", async (event) => {
        event.preventDefault();
        clearAlert();
        const url =
          currentMode === "signup"
            ? card.dataset.otpSignupAction
            : card.dataset.otpVerifyAction;
        const fieldName = contactInput ? contactInput.name : "contact";
        const payload = {
          [fieldName]: contactInput ? contactInput.value.trim() : "",
          otp_code: otpWidget.getCode(),
        };
        try {
          const data = await postJson(url, payload, card);
          handleAuthSuccess(data);
        } catch (err) {
          showAlert(err.message, "error");
        }
      });
    });

    updateUiState();
  });
})();
