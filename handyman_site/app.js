(function () {
  "use strict";

  const cfg = window.SITE_CONFIG || {
    brandName: "בול במקום",
    brandSubtitle: "הנדימן בקריות ובחיפה",
    phoneDisplay: "050-000-0000",
    phoneTel: "+972500000000",
    whatsappPhone: "972500000000",
    hours: "א׳–ה׳ 08:00–20:00 | ו׳ 08:00–14:00",
    defaultWhatsappIntro: "שלום, אשמח לתאם עבודת הנדימן ולקבל הערכת עלות:"
  };

  function hydrateConfig() {
    document.querySelectorAll("[data-brand-name]").forEach((el) => {
      el.textContent = cfg.brandName;
    });
    document.querySelectorAll("[data-brand-subtitle]").forEach((el) => {
      el.textContent = cfg.brandSubtitle;
    });
    document.querySelectorAll("[data-phone-display]").forEach((el) => {
      el.textContent = cfg.phoneDisplay;
    });
    document.querySelectorAll("[data-phone-link]").forEach((el) => {
      el.setAttribute("href", "tel:" + cfg.phoneTel);
    });
    document.querySelectorAll("[data-hours]").forEach((el) => {
      el.textContent = cfg.hours;
    });

    const directWaUrl =
      "https://wa.me/" +
      cfg.whatsappPhone +
      "?text=" +
      encodeURIComponent(cfg.defaultWhatsappIntro);
    document.querySelectorAll("[data-whatsapp-direct]").forEach((el) => {
      el.setAttribute("href", directWaUrl);
    });
  }

  function initQuickPicker() {
    const cards = Array.from(document.querySelectorAll(".service-pick-card"));
    const cityPills = Array.from(document.querySelectorAll(".city-pill"));
    const noteEl = document.getElementById("quick-note");
    const summaryEl = document.getElementById("quick-summary");
    const waBtn = document.getElementById("quick-wa-btn");
    const copyBtn = document.getElementById("quick-copy-btn");

    if (!cards.length || !summaryEl || !waBtn) return;

    function currentCity() {
      const active = cityPills.find((p) => p.getAttribute("aria-pressed") === "true");
      return active ? active.dataset.city : "קריות";
    }

    function updateState() {
      const selected = cards
        .filter((c) => c.getAttribute("aria-pressed") === "true")
        .map((c) => c.dataset.service);
      const city = currentCity();
      const note = noteEl ? noteEl.value.trim() : "";

      const pickedText = selected.length ? selected.join(", ") : "עבודת הנדימן כללית";
      summaryEl.textContent = "נבחר: " + pickedText + " • אזור: " + city;

      const lines = [
        cfg.defaultWhatsappIntro,
        "• עבודה: " + pickedText,
        "• אזור: " + city
      ];
      if (note) lines.push("• פרטים: " + note);

      const message = lines.join("\n");
      waBtn.setAttribute(
        "href",
        "https://wa.me/" + cfg.whatsappPhone + "?text=" + encodeURIComponent(message)
      );
      return message;
    }

    cards.forEach((card) => {
      card.addEventListener("click", () => {
        const pressed = card.getAttribute("aria-pressed") === "true";
        card.setAttribute("aria-pressed", pressed ? "false" : "true");
        updateState();
      });
    });

    cityPills.forEach((pill) => {
      pill.addEventListener("click", () => {
        cityPills.forEach((p) => p.setAttribute("aria-pressed", p === pill ? "true" : "false"));
        updateState();
      });
    });

    if (noteEl) {
      noteEl.addEventListener("input", updateState);
    }

    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const msg = updateState();
        const prev = copyBtn.textContent;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(msg);
          } else {
            const ta = document.createElement("textarea");
            ta.value = msg;
            ta.style.position = "fixed";
            ta.style.opacity = "0";
            document.body.appendChild(ta);
            ta.select();
            document.execCommand("copy");
            document.body.removeChild(ta);
          }
          copyBtn.textContent = "הועתק ✓";
        } catch (_) {
          copyBtn.textContent = "שגיאה בהעתקה";
        }
        window.setTimeout(() => {
          copyBtn.textContent = prev;
        }, 2000);
      });
    }

    updateState();
  }

  document.addEventListener("DOMContentLoaded", () => {
    hydrateConfig();
    initQuickPicker();
  });
})();
