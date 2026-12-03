"use strict";
// The side menu shared by every page. The page list lives here only, so adding a page is one line.
// Each entry is an ordinary link (same tab) plus a small link that opens the page in a new tab.
// `path` is the address on the Flask server; `file` is the same page in the static build (GitHub Pages), where the
// pages are plain files next to each other.

const SITE_PAGES = [
  { path: "/", file: "index.html", label: "Chimney and fan", hint: "main page" },
  { path: "/kiln", file: "kiln.html", label: "Whole kiln", hint: "ring of fireboxes" },
  { path: "/about", file: "about.html", label: "About and approval", hint: "design and open questions" },
];

function buildSiteNav(host, currentPath, staticBuild = false) {
  const addressOf = (page) => (staticBuild ? page.file : page.path);
  host.innerHTML = "";
  const title = document.createElement("div");
  title.className = "nav-title";
  title.textContent = "Kiln simulation";
  const list = document.createElement("ul");
  for (const page of SITE_PAGES) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = addressOf(page);
    link.className = "nav-link";
    const label = document.createElement("span");
    label.textContent = page.label;
    const hint = document.createElement("small");
    hint.textContent = page.hint;
    link.append(label, hint);
    if (addressOf(page) === currentPath) link.setAttribute("aria-current", "page");
    const tab = document.createElement("a");
    tab.href = addressOf(page);
    tab.target = "_blank";
    tab.rel = "noopener";
    tab.className = "nav-newtab";
    tab.textContent = "↗";
    tab.title = `Open ${page.label} in a new tab`;
    tab.setAttribute("aria-label", `Open ${page.label} in a new tab`);
    item.append(link, tab);
    list.appendChild(item);
  }
  host.append(title, list);
}

// The page the visitor is on, in the same form as the addresses above: "/kiln" on the server, "kiln.html" when static.
function currentPageAddress(staticBuild) {
  const path = window.location.pathname;
  if (staticBuild) return path.split("/").pop() || "index.html";
  return path.replace(/\/+$/, "") || "/";
}

if (typeof document !== "undefined") {
  const siteNavHost = document.getElementById("sitenav");
  const staticBuild = document.documentElement.dataset.build === "static";
  if (siteNavHost) buildSiteNav(siteNavHost, currentPageAddress(staticBuild), staticBuild);
}
if (typeof module !== "undefined") module.exports = { buildSiteNav, currentPageAddress, SITE_PAGES };
