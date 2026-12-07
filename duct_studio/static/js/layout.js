// Screen layout: foldable panel sections, hide/show of the side panels, remembered in localStorage.
// Only touches the page structure (no model code), so it can be loaded first.

const STORAGE_KEY = 'duct-studio-layout';

/** Sections that start folded the first time (nothing is stored yet). Everything else starts open. */
export const FOLDED_BY_DEFAULT = ['Materials', 'Scan (Poly scan)', 'History', 'Display', 'Sketch on face', 'Saved sketches'];

export function loadState() {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY)) ?? {}; } catch { return {}; }
}

export function saveState(state) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch { /* private mode: keep going unsaved */ }
}

/** Is a section with this heading folded? A stored "*" entry sets the default for headings not stored. */
export function isFolded(state, title) {
  const folds = state.folds ?? {};
  if (title in folds) return folds[title];
  if ('*' in folds) return folds['*'] === 'folded';
  return FOLDED_BY_DEFAULT.includes(title);
}

/**
 * Make every `h3` heading in the side panels a fold handle: the siblings after it (up to the next h3) go
 * into a `.fold-body` that is hidden when folded. Headings are found by their text, so the state survives
 * panels being rebuilt.
 */
export function makeFoldable(root, state, onChange) {
  for (const heading of root.querySelectorAll('h3')) {
    if (heading.dataset.foldable) continue;
    heading.dataset.foldable = '1';
    const title = heading.textContent.trim();
    const body = document.createElement('div');
    body.className = 'fold-body';
    let next = heading.nextSibling;
    while (next && next.nodeName !== 'H3') {
      const following = next.nextSibling;
      body.append(next);
      next = following;
    }
    heading.after(body);
    heading.classList.add('fold-handle');
    heading.tabIndex = 0;
    heading.setAttribute('role', 'button');
    const apply = (folded) => {
      heading.classList.toggle('folded', folded);
      heading.setAttribute('aria-expanded', String(!folded));
      body.hidden = folded;
    };
    apply(isFolded(state, title));
    const toggle = () => {
      const folded = !heading.classList.contains('folded');
      apply(folded);
      (state.folds ??= {})[title] = folded;
      onChange();
    };
    heading.addEventListener('click', toggle);
    heading.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
  }
}

/** Fold or unfold every section of both panels (the "fold all" buttons). */
export function setAllFolded(folded, state, onChange) {
  for (const heading of document.querySelectorAll('.fold-handle')) {
    if (heading.classList.contains('folded') !== folded) heading.click();
  }
  onChange();
}

/** Tell the rest of the page that the views changed size (main.js re-fits the top and side views). */
export function announceLayoutChange() {
  window.dispatchEvent(new Event('resize'));
  window.dispatchEvent(new CustomEvent('layout-changed'));
}

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/** Limits and defaults of everything that can be dragged. Sizes in px for the panels, percent for the views. */
export const LIMITS = {
  left: { min: 140, max: 520 }, right: { min: 200, max: 640 },
  orthoW: { min: 15, max: 60, initial: 30 }, topH: { min: 15, max: 85, initial: 50 }, belowH: { min: 15, max: 60, initial: 34 },
};

/** Apply stored sizes as CSS variables. A missing value keeps the stylesheet default. */
export function applySizes(state) {
  const app = document.getElementById('app'), stage = document.getElementById('stage');
  const sizes = state.sizes ?? {};
  const set = (element, name, value, unit) => (value == null ? element.style.removeProperty(name) : element.style.setProperty(name, `${value}${unit}`));
  set(app, '--left-w', sizes.left, 'px');
  set(app, '--right-w', sizes.right, 'px');
  set(stage, '--ortho-w', sizes.orthoW, '%');
  set(stage, '--top-h', sizes.topH, '%');
  set(stage, '--below-h', sizes.belowH, '%');
  stage.classList.toggle('views-below', !!state.viewsBelow);
}

/**
 * Draggable dividers: between the left panel and the stage, the stage and the right panel, the 3D view and the
 * top/side views, and between the top and the side view. Double-click a divider to reset it. Sizes are remembered.
 */
function bindSplitters(state, onChange) {
  const app = document.getElementById('app'), stage = document.getElementById('stage');
  const define = [
    { id: 'sp-left', parent: app, key: 'left', value: (e) => e.clientX - app.getBoundingClientRect().left, area: 'panel' },
    { id: 'sp-right', parent: app, key: 'right', value: (e) => app.getBoundingClientRect().right - e.clientX, area: 'panel' },
    { id: 'sp-ortho-w', parent: stage, key: 'orthoW', value: (e) => { const r = stage.getBoundingClientRect(); return (r.right - e.clientX) / r.width * 100; } },
    { id: 'sp-ortho-h', parent: stage, key: 'topH', value: (e) => { const r = stage.getBoundingClientRect(); return (e.clientY - r.top) / r.height * 100; } },
    { id: 'sp-below', parent: stage, key: 'belowH', value: (e) => { const r = stage.getBoundingClientRect(); return (r.bottom - e.clientY) / r.height * 100; } },
  ];
  for (const spec of define) {
    const bar = Object.assign(document.createElement('div'), { id: spec.id, className: 'splitter', title: 'Drag to resize, double-click to reset' });
    spec.parent.append(bar);
    const limits = LIMITS[spec.key];
    let dragging = false;
    bar.addEventListener('pointerdown', (e) => { dragging = true; bar.setPointerCapture(e.pointerId); bar.classList.add('active'); e.preventDefault(); });
    bar.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      (state.sizes ??= {})[spec.key] = Math.round(clamp(spec.value(e), limits.min, limits.max) * 10) / 10;
      applySizes(state);
      window.dispatchEvent(new Event('resize'));
    });
    const end = () => { if (!dragging) return; dragging = false; bar.classList.remove('active'); onChange(); announceLayoutChange(); };
    bar.addEventListener('pointerup', end);
    bar.addEventListener('pointercancel', end);
    bar.addEventListener('dblclick', () => { delete (state.sizes ??= {})[spec.key]; applySizes(state); onChange(); announceLayoutChange(); });
  }
}

function addToolbarButton(id, label, title, onClick) {
  const button = Object.assign(document.createElement('button'), { id, textContent: label, title });
  button.addEventListener('click', onClick);
  document.getElementById('btn-layout').before(button);
  return button;
}

/** Hide or show the left (parts and tools) and right (chat and selection) panels: keys `[` and `]`. */
function bindPanelToggles(state, onChange) {
  const app = document.getElementById('app');
  const set = (side, hidden) => {
    app.classList.toggle(`hide-${side}`, hidden);
    document.getElementById(`btn-${side}`)?.classList.toggle('on', !hidden);
    (state.hidden ??= {})[side] = hidden;
    onChange();
    announceLayoutChange();
  };
  const buttons = { left: addToolbarButton('btn-left', 'Parts', 'Show or hide the left panel ([)', () => set('left', !app.classList.contains('hide-left'))),
                    right: addToolbarButton('btn-right', 'Chat', 'Show or hide the right panel (])', () => set('right', !app.classList.contains('hide-right'))) };
  for (const side of ['left', 'right']) {
    app.classList.toggle(`hide-${side}`, !!state.hidden?.[side]);
    buttons[side].classList.toggle('on', !state.hidden?.[side]);
  }
  document.addEventListener('keydown', (e) => {
    if (e.target.closest?.('input, textarea, select') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '[') buttons.left.click();
    if (e.key === ']') buttons.right.click();
  });
}

/** Set up the layout once the panels exist. Returns the state object (for later stages). */
export function initLayout() {
  const state = loadState();
  const save = () => saveState(state);
  for (const id of ['left', 'right']) makeFoldable(document.getElementById(id), state, save);
  bindPanelToggles(state, save);
  applySizes(state);
  bindSplitters(state, save);
  const below = addToolbarButton('btn-below', 'Views below', 'Put the top and side views under the 3D view instead of beside it', () => {
    state.viewsBelow = !state.viewsBelow;
    below.classList.toggle('on', state.viewsBelow);
    applySizes(state);
    save();
    announceLayoutChange();
  });
  below.classList.toggle('on', !!state.viewsBelow);
  addToolbarButton('btn-foldall', 'Fold all', 'Fold every panel section (click again to open them)', (e) => {
    const folding = e.currentTarget.dataset.mode !== 'open';
    setAllFolded(folding, state, save);
    e.currentTarget.dataset.mode = folding ? 'open' : 'fold';
    e.currentTarget.textContent = folding ? 'Open all' : 'Fold all';
  });
  return state;
}
