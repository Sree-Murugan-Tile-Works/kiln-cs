// Live updates from the server: reload when the spec or the sketches file changes on disk.
export function connectEvents({ onModel, onSketches }) {
  const source = new EventSource('/api/events');
  source.addEventListener('model', (e) => onModel(JSON.parse(e.data)));
  source.addEventListener('sketches', (e) => onSketches(JSON.parse(e.data)));
  source.addEventListener('open', () => { document.body.dataset.events = 'open'; });
  return source;
}
