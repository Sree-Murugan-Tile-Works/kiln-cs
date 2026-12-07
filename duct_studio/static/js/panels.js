// Left-hand panels: part list, material legend and display options.
import { on } from './bus.js';

export function buildPanels(world, { onFocus, onXray }) {
  const list = document.getElementById('parts-list');
  const legend = document.getElementById('legend');
  list.replaceChildren();
  legend.replaceChildren();
  for (const [key, info] of Object.entries(world.model.materials)) {
    const li = document.createElement('li');
    li.dataset.material = key;
    li.innerHTML = `<span class="swatch" style="background:${info.color}"></span>${info.label}
      <label class="legend-xray"><input type="checkbox" class="xray"> x-ray</label>`;
    li.querySelector('.xray').addEventListener('change', (e) => onXray(key, e.target.checked));
    legend.append(li);
  }
  for (const part of world.model.parts) {
    const color = world.model.materials[part.material].color;
    const li = document.createElement('li');
    li.dataset.part = part.id;
    const box = Object.assign(document.createElement('input'), { type: 'checkbox', checked: true });
    box.addEventListener('change', () => world.setPartVisible(part.id, box.checked));
    const name = Object.assign(document.createElement('span'), { className: 'part-name', textContent: part.label,
      title: `${part.id}: click to focus` });
    name.addEventListener('click', () => onFocus(part.id));
    li.append(box, Object.assign(document.createElement('span'), { className: 'swatch' }), name);
    li.children[1].style.background = color;
    list.append(li);
  }
}

export function bindDisplayOptions(world, dimensions) {
  const bind = (id, fn) => {
    const el = document.getElementById(id);
    el.addEventListener('change', () => fn(el.checked));
    fn(el.checked);
  };
  bind('opt-edges', (v) => world.setEdges(v));
  bind('opt-wire', (v) => world.setWireframe(v));
  bind('opt-grid', (v) => world.setGrid(v));
  bind('opt-axes', (v) => world.setAxes(v));
  bind('opt-dims', (v) => dimensions.setEnabled(v));
}

export function showBanner(text) {
  const banner = document.getElementById('banner');
  banner.hidden = !text;
  banner.textContent = text || '';
}
