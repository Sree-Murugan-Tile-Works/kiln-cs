// Tiny event bus so the modules (viewer, panels, selection, chat ...) stay decoupled.
const target = new EventTarget();

export function emit(name, detail) {
  target.dispatchEvent(new CustomEvent(name, { detail }));
}

export function on(name, handler) {
  target.addEventListener(name, (event) => handler(event.detail));
}
