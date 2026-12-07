// Chat panel: talk to Claude from inside the tool. Messages go to the server log; replies are polled.
import { toSpec } from './coords.js';

const POLL_MS = 1000;
const round = (v) => Math.round(v);

export class ChatPanel {
  /** `gather` returns { selection, sketch, view, screenshot } for the checked attachments. */
  constructor(root, gather) {
    this.root = root;
    this.gather = gather;
    this.log = root.querySelector('#chat-log');
    this.input = root.querySelector('#chat-input');
    this.status = root.querySelector('#chat-status');
    this.last = 0;
    this.waiting = false;
    root.querySelector('#chat-send').addEventListener('click', () => this.send());
    this.input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this.send(); }
    });
    this.poll();
    setInterval(() => this.poll(), POLL_MS);
  }

  attachments() {
    const checked = (id) => this.root.querySelector(id).checked;
    return { selection: checked('#att-selection'), sketch: checked('#att-sketch'),
      view: checked('#att-view'), screenshot: checked('#att-screenshot') };
  }

  async send() {
    const text = this.input.value.trim();
    if (!text) return;
    const body = { text, ...this.gather(this.attachments()) };
    this.status.textContent = 'Sending…';
    const response = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body) });
    if (!response.ok) {
      this.status.textContent = `Not sent: ${(await response.json()).error}`;
      return;
    }
    this.input.value = '';
    this.waiting = true;
    this.status.textContent = 'Sent. Waiting for Claude…';
    await this.poll();
  }

  async poll() {
    let data;
    try {
      data = await (await fetch(`/api/chat?after=${this.last}`)).json();
    } catch { return; }
    for (const message of data.messages ?? []) this.add(message);
    document.body.dataset.chatSeq = String(this.last);
  }

  add(message) {
    if (message.seq <= this.last) return;   // two polls can fetch the same message at once
    this.last = message.seq;
    const el = document.createElement('div');
    el.className = `msg ${message.role}`;
    el.dataset.seq = message.seq;
    const text = Object.assign(document.createElement('div'), { className: 'msg-text', textContent: message.text });
    el.append(text);
    const chips = this.chips(message.context ?? {});
    if (chips.length) {
      const row = Object.assign(document.createElement('div'), { className: 'chips' });
      chips.forEach((c) => row.append(Object.assign(document.createElement('span'), { className: 'chip', textContent: c })));
      el.append(row);
    }
    this.log.append(el);
    this.log.scrollTop = this.log.scrollHeight;
    if (message.role === 'claude') { this.waiting = false; this.status.textContent = ''; }
  }

  chips(context) {
    const chips = [];
    const edges = (context.selection ?? []).filter((id) => id.includes('/edge:')).length;
    const faces = (context.selection?.length ?? 0) - edges;
    if (faces) chips.push(`${faces} face(s)`);
    if (edges) chips.push(`${edges} edge(s)`);
    if (context.sketch) chips.push(`sketch: ${context.sketch.name}`);
    if (context.view) chips.push('view');
    if (context.screenshot) chips.push('screenshot');
    return chips;
  }
}

/** The camera, cuts and hidden parts as plain numbers (spec mm) so Claude can reason about the view. */
export function describeView({ mainView, section, inside, world }) {
  const cam = mainView.camera, target = mainView.controls.target;
  return {
    camera: toSpec(cam.position).map(round),
    looking_at: toSpec(target).map(round),
    inside_duct: inside.active,
    cuts: section.cuts.map((c, i) => ({ axis: 'xyz'[i], ...c })).filter((c) => c.on)
      .map(({ axis, position, keepAbove }) => ({ axis, position_mm: position, keeps: keepAbove ? 'above' : 'below' })),
    hidden_parts: [...world.parts].filter(([, p]) => !p.root.visible).map(([id]) => id),
  };
}
