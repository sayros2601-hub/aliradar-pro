(function () {
  "use strict";

  const cfg = window.SITE_CONFIG || {
    brandName: "בול במקום",
    phoneDisplay: "054-585-6517",
    phoneTel: "+972545856517",
    whatsappPhone: "972545856517",
    hours: "א׳–ה׳ 08:00–20:00  |  ו׳ 08:00–14:00",
    defaultWhatsappIntro: "היי ארתור, אשמח להצעת מחיר לעבודת הנדימן בחיפה/קריות:"
  };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-brand-name]").forEach((el) => {
      el.textContent = cfg.brandName;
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

    const directWa =
      "https://wa.me/" +
      cfg.whatsappPhone +
      "?text=" +
      encodeURIComponent(cfg.defaultWhatsappIntro);
    document.querySelectorAll("[data-whatsapp-direct]").forEach((el) => {
      el.setAttribute("href", directWa);
    });

    document.querySelectorAll(".tile[data-task]").forEach((tile) => {
      const task = tile.getAttribute("data-task");
      const msg = "היי ארתור, אשמח להצעת מחיר עבור: " + task;
      tile.setAttribute(
        "href",
        "https://wa.me/" + cfg.whatsappPhone + "?text=" + encodeURIComponent(msg)
      );
    });

    const header = document.getElementById("site-header");
    if (header) {
      const syncHeader = () => {
        header.classList.toggle("is-solid", window.scrollY > 40);
      };
      syncHeader();
      window.addEventListener("scroll", syncHeader, { passive: true });
    }

    const hero = document.getElementById("hero");
    const stickyBar = document.getElementById("mobile-sticky-bar");
    if (hero && stickyBar && "IntersectionObserver" in window) {
      document.documentElement.classList.add("has-io");
      const observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            stickyBar.classList.toggle("show", !entry.isIntersecting);
          });
        },
        { threshold: 0 }
      );
      observer.observe(hero);
    }
  });
})();
