(function () {
  "use strict";

  const cfg = window.SITE_CONFIG || {
    brandName: "הנדימן · חיפה והקריות",
    phoneDisplay: "050-000-0000",
    phoneTel: "+972500000000",
    whatsappPhone: "972500000000",
    hours: "א׳–ה׳ 08:00–20:00  |  ו׳ 08:00–14:00",
    defaultWhatsappIntro: "היי, אשמח להצעת מחיר לעבודת הנדימן בחיפה/קריות"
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

    const baseWa =
      "https://wa.me/" +
      cfg.whatsappPhone +
      "?text=" +
      encodeURIComponent(cfg.defaultWhatsappIntro);

    document.querySelectorAll("[data-whatsapp-direct]").forEach((el) => {
      el.setAttribute("href", baseWa);
    });

    document.querySelectorAll(".service-row[data-task]").forEach((row) => {
      const task = row.getAttribute("data-task");
      const msg = "היי, אשמח להצעת מחיר עבור " + task + " (אזור חיפה והקריות).";
      row.setAttribute(
        "href",
        "https://wa.me/" + cfg.whatsappPhone + "?text=" + encodeURIComponent(msg)
      );
    });
  });
})();
