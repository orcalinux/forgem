/* Small enhancements for the ForgeM documentation site. No network access, no tracking. */
(function () {
  "use strict";

  function openSearch(event) {
    var toggle = document.querySelector("[data-md-toggle='search']");
    var input = document.querySelector("[data-md-component='search-query']");
    if (!toggle || !input) return;
    if (event) event.preventDefault();
    toggle.checked = true;
    toggle.dispatchEvent(new Event("change"));
    window.setTimeout(function () { input.focus(); }, 0);
  }

  function enhance() {
    document.querySelectorAll("[data-fm-search]").forEach(function (button) {
      if (button.dataset.fmReady) return;
      button.dataset.fmReady = "1";
      button.addEventListener("click", openSearch);
      button.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") openSearch(event);
      });
    });
    document.querySelectorAll(".md-content a[href^='http']").forEach(function (link) {
      link.setAttribute("rel", "noopener noreferrer");
      if (!link.title) link.title = link.href;
    });
    if (document.querySelector(".fm-hero")) document.body.classList.add("fm-home");
    applyPalette();
  }

  function applyPalette() {
    var logo = document.querySelector(".md-logo img");
    if (logo) {
      var dark = document.body.getAttribute("data-md-color-scheme") === "slate";
      logo.src = logo.src.replace(/forgem-mark(?:-dark)?\.svg/, dark ? "forgem-mark-dark.svg" : "forgem-mark.svg");
    }
    renderDiagrams();
  }

  // Mermaid scales a wide diagram down to the column; below 80 % the labels become
  // unreadable, so keep that floor and let the diagram scroll sideways instead.
  function keepReadable(diagram) {
    var svg = diagram.querySelector("svg");
    var box = svg && svg.viewBox && svg.viewBox.baseVal;
    if (!box || !box.width) return;
    svg.style.minWidth = Math.round(box.width * 0.8) + "px";
  }

  var rendering = false;
  async function renderDiagrams() {
    if (!window.mermaid || rendering) return;
    var diagrams = document.querySelectorAll(".fm-diagram");
    if (!diagrams.length) return;
    rendering = true;
    var style = getComputedStyle(document.body);
    var scheme = document.body.getAttribute("data-md-color-scheme");
    window.mermaid.initialize({
      startOnLoad: false, securityLevel: "strict", theme: "base",
      flowchart: {nodeSpacing: 28, rankSpacing: 36, padding: 10, wrappingWidth: 150},
      state: {nodeSpacing: 28, rankSpacing: 36},
      themeVariables: {
        darkMode: scheme === "slate",
        fontFamily: "Inter, sans-serif",
        fontSize: "14px",
        primaryColor: style.getPropertyValue("--md-mermaid-node-bg-color").trim(),
        primaryTextColor: style.getPropertyValue("--fm-text").trim(),
        primaryBorderColor: style.getPropertyValue("--fm-accent").trim(),
        lineColor: style.getPropertyValue("--fm-text-2").trim(),
        secondaryColor: style.getPropertyValue("--fm-panel").trim(),
        clusterBkg: style.getPropertyValue("--fm-page").trim(),
        clusterBorder: style.getPropertyValue("--fm-border").trim(),
        titleColor: style.getPropertyValue("--fm-text-2").trim()
      }
    });
    try {
      for (var diagram of diagrams) {
        if (diagram.dataset.fmScheme === scheme) continue;
        if (!diagram.dataset.fmSource) diagram.dataset.fmSource = diagram.textContent;
        diagram.textContent = diagram.dataset.fmSource;
        diagram.removeAttribute("data-processed");
        await window.mermaid.run({nodes: [diagram]});
        keepReadable(diagram);
        diagram.dataset.fmScheme = scheme;
      }
    } catch (error) {
      console.error("ForgeM diagram rendering failed", error);
    } finally {
      rendering = false;
    }
  }

  window.forgemOpenSearch = openSearch;
  document.addEventListener("DOMContentLoaded", function () {
    new MutationObserver(applyPalette).observe(document.body, {
      attributes: true, attributeFilter: ["data-md-color-scheme"]
    });
  });
  if (window.document$ && typeof window.document$.subscribe === "function") {
    window.document$.subscribe(enhance);
  } else {
    document.addEventListener("DOMContentLoaded", enhance);
  }
})();
