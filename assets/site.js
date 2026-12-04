(() => {
  "use strict";

  const liveRegion = document.createElement("div");
  liveRegion.className = "visually-hidden";
  liveRegion.setAttribute("aria-live", "polite");
  liveRegion.setAttribute("aria-atomic", "true");
  document.body.appendChild(liveRegion);

  function announce(message) {
    liveRegion.textContent = "";
    window.setTimeout(() => {
      liveRegion.textContent = message;
    }, 10);
  }

  // Responsive navigation disclosure on narrow viewports
  const siteNav = document.querySelector(".site-nav");
  const toggleBtn = document.querySelector("[data-nav-toggle]");
  const navList = document.querySelector("[data-nav-list]");
  if (siteNav && toggleBtn && navList) {
    const media = window.matchMedia("(max-width: 52rem)");

    const closeNav = ({ restoreFocus = false } = {}) => {
      toggleBtn.setAttribute("aria-expanded", "false");
      navList.hidden = true;
      if (restoreFocus) {
        toggleBtn.focus();
      }
    };

    const syncMenuLayout = () => {
      if (media.matches) {
        toggleBtn.hidden = false;
        const isExpanded = toggleBtn.getAttribute("aria-expanded") === "true";
        navList.hidden = !isExpanded;
      } else {
        toggleBtn.hidden = true;
        toggleBtn.setAttribute("aria-expanded", "false");
        navList.hidden = false;
      }
    };

    toggleBtn.addEventListener("click", () => {
      const next = toggleBtn.getAttribute("aria-expanded") !== "true";
      toggleBtn.setAttribute("aria-expanded", String(next));
      navList.hidden = !next;
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && media.matches && toggleBtn.getAttribute("aria-expanded") === "true") {
        closeNav({ restoreFocus: true });
      }
    });

    document.addEventListener("click", (event) => {
      if (
        media.matches &&
        toggleBtn.getAttribute("aria-expanded") === "true" &&
        event.target instanceof Node &&
        !siteNav.contains(event.target)
      ) {
        closeNav();
      }
    });

    siteNav.addEventListener("focusout", (event) => {
      if (
        media.matches &&
        toggleBtn.getAttribute("aria-expanded") === "true" &&
        event.relatedTarget instanceof Node &&
        !siteNav.contains(event.relatedTarget)
      ) {
        closeNav();
      }
    });

    if (typeof media.addEventListener === "function") {
      media.addEventListener("change", syncMenuLayout);
    } else if (typeof media.addListener === "function") {
      media.addListener(syncMenuLayout);
    }
    syncMenuLayout();
  }

  // Copy-to-clipboard buttons preserving screen-reader context spans
  document.querySelectorAll("[data-copy-target]").forEach((button) => {
    button.addEventListener("click", async () => {
      const targetId = button.getAttribute("data-copy-target");
      const codeEl = targetId ? document.getElementById(targetId) : null;
      if (!codeEl) return;

      const text = codeEl.textContent || "";
      try {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
          await navigator.clipboard.writeText(text);
        } else {
          return;
        }
        const labelEl = button.querySelector("[data-copy-label]") || button;
        const original = labelEl.textContent;
        labelEl.textContent = "Copied";
        announce("Code snippet copied to clipboard.");
        window.setTimeout(() => {
          labelEl.textContent = original;
        }, 1600);
      } catch (_err) {
        announce("Unable to copy automatically; select text directly.");
      }
    });
  });
})();
