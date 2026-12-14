(function () {
  "use strict";

  const cfg = window.SITE_CONFIG || {
    brandName: "קריות פיקס",
    brandSubtitle: "הנדימן בחיפה והקריות",
    phoneDisplay: "050-000-0000",
    phoneTel: "+972500000000",
    whatsappPhone: "972500000000",
    hours: "א׳–ה׳ 08:00–20:00 | ו׳ 08:00–14:00",
    languagesNote: "דובר עברית ורוסית",
    defaultWhatsappIntro: "היי, הגעתי דרך האתר ואשמח להצעת מחיר לעבודת הנדימן:",
    areas: ["קריית ביאליק", "קריית מוצקין", "קריית ים", "קריית אתא", "קריית חיים", "חיפה", "נשר", "טירת כרמל"]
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
    document.querySelectorAll("[data-languages-note]").forEach((el) => {
      el.textContent = cfg.languagesNote;
    });

    const directWaUrl =
      "https://wa.me/" +
      cfg.whatsappPhone +
      "?text=" +
      encodeURIComponent(cfg.defaultWhatsappIntro + " אשמח לפרטים.");
    document.querySelectorAll("[data-whatsapp-direct]").forEach((el) => {
      el.setAttribute("href", directWaUrl);
    });

    const areaSelect = document.getElementById("quote-area");
    if (areaSelect && Array.isArray(cfg.areas) && cfg.areas.length > 0) {
      areaSelect.innerHTML = "";
      cfg.areas.forEach((area) => {
        const opt = document.createElement("option");
        opt.value = area;
        opt.textContent = area;
        areaSelect.appendChild(opt);
      });
    }
  }

  function initMobileNav() {
    const toggle = document.getElementById("nav-toggle");
    const nav = document.getElementById("site-nav");
    if (!toggle || !nav) return;

    function closeNav() {
      nav.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    }

    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });

    nav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", closeNav);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeNav();
    });

    document.addEventListener("click", (e) => {
      if (!nav.contains(e.target) && !toggle.contains(e.target)) {
        closeNav();
      }
    });
  }

  function initQuoteBuilder() {
    const taskChips = Array.from(document.querySelectorAll(".task-chip"));
    const filterTabs = Array.from(document.querySelectorAll("#task-filter-tabs .filter-tab"));
    const areaEl = document.getElementById("quote-area");
    const wallEl = document.getElementById("quote-wall");
    const notesEl = document.getElementById("quote-notes");
    const estimateEl = document.getElementById("quote-estimate");
    const bundleBadge = document.getElementById("quote-bundle-badge");
    const previewEl = document.getElementById("quote-preview");
    const waBtn = document.getElementById("quote-whatsapp-btn");
    const copyBtn = document.getElementById("quote-copy-btn");

    if (!taskChips.length || !previewEl || !waBtn) return;

    function computeEstimate(selected) {
      if (selected.length === 0) {
        return { text: "החל מ-200 ₪ (לפי סוג העבודה)", bundled: false };
      }
      const parsed = selected
        .map((btn) => ({
          min: Number(btn.dataset.min || 200),
          max: Number(btn.dataset.max || 300),
          extraMin: Number(btn.dataset.extraMin || 100),
          extraMax: Number(btn.dataset.extraMax || 180)
        }))
        .sort((a, b) => b.max - a.max);

      let totalMin = Math.max(200, parsed[0].min);
      let totalMax = parsed[0].max;

      for (let i = 1; i < parsed.length; i++) {
        totalMin += parsed[i].extraMin;
        totalMax += parsed[i].extraMax;
      }

      const fmt = (n) => n.toLocaleString("en-US");
      return {
        text: `${fmt(totalMin)}–${fmt(totalMax)} ₪ (הערכה לפני סגירה סופית)`,
        bundled: selected.length >= 2
      };
    }

    function buildMessage() {
      const selected = taskChips.filter((btn) => btn.getAttribute("aria-pressed") === "true");
      const area = areaEl ? areaEl.value : "חיפה / קריות";
      const wall = wallEl ? wallEl.value : "";
      const notes = notesEl ? notesEl.value.trim() : "";

      const lines = [cfg.defaultWhatsappIntro];
      if (selected.length > 0) {
        lines.push("• משימות נדרשות: " + selected.map((b) => b.dataset.task).join(", "));
      } else {
        lines.push("• אשמח להתייעץ לגבי עבודת הנדימן בבית");
      }
      lines.push("• אזור: " + area);
      if (wall && wall !== "לא רלוונטי / לא ידוע") {
        lines.push("• משטח / קיר: " + wall);
      }
      if (notes) {
        lines.push("• פרטים נוספים: " + notes);
      }

      const message = lines.join("\n");
      const estimate = computeEstimate(selected);

      if (estimateEl) estimateEl.textContent = estimate.text;
      if (bundleBadge) {
        bundleBadge.classList.toggle("is-visible", estimate.bundled);
      }
      previewEl.textContent = message;
      waBtn.setAttribute(
        "href",
        "https://wa.me/" + cfg.whatsappPhone + "?text=" + encodeURIComponent(message)
      );
      return message;
    }

    taskChips.forEach((chip) => {
      chip.addEventListener("click", () => {
        const pressed = chip.getAttribute("aria-pressed") === "true";
        chip.setAttribute("aria-pressed", pressed ? "false" : "true");
        const mark = chip.querySelector(".task-chip-mark");
        if (mark) mark.textContent = pressed ? "+" : "✓";
        buildMessage();
      });
    });

    filterTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const cat = tab.dataset.filter || "all";
        filterTabs.forEach((t) => t.classList.toggle("is-active", t === tab));
        taskChips.forEach((chip) => {
          const match = cat === "all" || chip.dataset.category === cat;
          chip.hidden = !match;
        });
      });
    });

    [areaEl, wallEl, notesEl].forEach((el) => {
      if (!el) return;
      el.addEventListener("input", buildMessage);
      el.addEventListener("change", buildMessage);
    });

    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const msg = buildMessage();
        const prevText = copyBtn.textContent;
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
          copyBtn.textContent = "ההודעה הועתקה ✓";
        } catch (_) {
          copyBtn.textContent = "סמנו והעתיקו מתיבת התצוגה";
        }
        window.setTimeout(() => {
          copyBtn.textContent = prevText;
        }, 2200);
      });
    }

    buildMessage();
  }

  function initPricingFilter() {
    const tabs = Array.from(document.querySelectorAll("#pricing-filter-tabs .filter-tab"));
    const rows = Array.from(document.querySelectorAll(".price-row"));
    if (!tabs.length || !rows.length) return;

    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const cat = tab.dataset.priceFilter || "all";
        tabs.forEach((t) => t.classList.toggle("is-active", t === tab));
        rows.forEach((row) => {
          const match = cat === "all" || row.dataset.priceCategory === cat;
          row.hidden = !match;
        });
      });
    });
  }

  function initFaq() {
    const triggers = Array.from(document.querySelectorAll(".faq-trigger"));
    triggers.forEach((btn) => {
      btn.addEventListener("click", () => {
        const expanded = btn.getAttribute("aria-expanded") === "true";
        const panelId = btn.getAttribute("aria-controls");
        const panel = panelId ? document.getElementById(panelId) : null;
        btn.setAttribute("aria-expanded", expanded ? "false" : "true");
        if (panel) panel.hidden = expanded;
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    hydrateConfig();
    initMobileNav();
    initQuoteBuilder();
    initPricingFilter();
    initFaq();
  });
})();
