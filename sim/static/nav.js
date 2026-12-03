"use strict";
// The side menu shared by every page. The page list lives here only, so adding a page is one line.
// Each entry is an ordinary link (same tab) plus a small link that opens the page in a new tab.

const SITE_PAGES = [
  { path: "/", label: "Chimney and fan", hint: "main page" },
  { path: "/kiln", label: "Whole kiln", hint: "ring of fireboxes" },
  { path: "/about", label: "About and approval", hint: "design and open questions" },
];

function buildSiteNav(host, currentPath) {
  host.innerHTML = "";
  const title = document.createElement("div");
  title.className = "nav-title";
  title.textContent = "Kiln simulation";
  const list = document.createElement("ul");
  for (const page of SITE_PAGES) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = page.path;
    link.className = "nav-link";
    const label = document.createElement("span");
    label.textContent = page.label;
    const hint = document.createElement("small");
    hint.textContent = page.hint;
    link.append(label, hint);
    if (page.path === currentPath) link.setAttribute("aria-current", "page");
    const tab = document.createElement("a");
    tab.href = page.path;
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

const siteNavHost = document.getElementById("sitenav");
if (siteNavHost) buildSiteNav(siteNavHost, window.location.pathname.replace(/\/+$/, "") || "/");
