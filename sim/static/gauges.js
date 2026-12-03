"use strict";
// Round dial gauges for the simple view. This file only draws: every number is handed in by app.js
// (which gets them from the Python simulation), so no process maths lives here.
//
// A dial definition (see GAUGES in app.js) is:
//   title, unit, digits
//   range(values)  -> [min, max]        scale of the dial
//   value(record)  -> number | null     what the needle shows
//   marker(record) -> number | null     optional tick, e.g. the setpoint or the commanded speed
//   markerLabel                         what the tick means, written under the number
//   zones(values)  -> [[from, to, cssColourVariable], ...]   coloured bands behind the needle
//   note(record)   -> [text, "warn" | "bad"] | null   a state message that replaces the marker caption
//
// A value outside the scale is shown in red with a "below range" / "above range" caption, never
// just pegged at the end of the arc.

const Gauges = (() => {
  const SWEEP_START = 0.75 * Math.PI;        // 135 degrees: lower left
  const SWEEP_LENGTH = 1.5 * Math.PI;        // 270 degrees round to lower right
  const MAX_TICKS = 6;                       // most labelled ticks on one dial
  const TITLE_ROOM_PX = 26;                  // space kept above the dial for its title

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const fmt = (v, d) => (v === null || v === undefined || Number.isNaN(v)) ? "–" : Number(v).toFixed(d);

  const dials = [];

  // Round tick values (multiples of 1, 2, 2.5, 5 or 10 times a power of ten) that fit the scale.
  function niceTicks(lo, hi) {
    const rough = (hi - lo) / (MAX_TICKS - 1);
    const power = Math.pow(10, Math.floor(Math.log10(rough)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((candidate) => candidate >= rough) || 10 * power;
    const ticks = [];
    for (let tick = Math.ceil(lo / step - 1e-9) * step; tick <= hi + 1e-9; tick += step) ticks.push(tick);
    return { ticks, step };
  }

  function init(host, definitions) {
    host.innerHTML = "";
    dials.length = 0;
    for (const definition of definitions) {
      const card = document.createElement("div");
      card.className = "gauge";
      const canvas = document.createElement("canvas");
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", definition.title);
      card.appendChild(canvas);
      host.appendChild(card);
      dials.push({ definition, canvas });
    }
  }

  // Where a value sits against the scale: "below", "above", "in", or "none" when there is no value.
  function rangeState(value, lo, hi) {
    if (value === null || value === undefined || Number.isNaN(value)) return "none";
    if (value < lo) return "below";
    if (value > hi) return "above";
    return "in";
  }

  const RANGE_NOTES = { below: ["▼ below range", "bad"], above: ["▲ above range", "bad"] };

  // Angle on the dial for a value; values outside the scale are held at the ends of the arc.
  function angleFor(value, lo, hi) {
    const fraction = Math.max(0, Math.min(1, (value - lo) / (hi - lo)));
    return SWEEP_START + fraction * SWEEP_LENGTH;
  }

  function drawArc(ctx, cx, cy, radius, from, to, colour, width) {
    ctx.beginPath();
    ctx.arc(cx, cy, radius, from, to);
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.lineCap = "butt";
    ctx.stroke();
  }

  function drawDial(dial, values, record) {
    const { definition, canvas } = dial;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;                      // hidden view: nothing to draw
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const [lo, hi] = definition.range(values);
    const value = record ? definition.value(record) : null;
    const marker = record && definition.marker ? definition.marker(record) : null;
    const radius = Math.min(width * 0.5 - 32, (height - TITLE_ROOM_PX) * 0.5 - 14);
    const cx = width / 2, cy = TITLE_ROOM_PX + radius + 12;
    const band = Math.max(8, radius * 0.16);

    drawArc(ctx, cx, cy, radius, SWEEP_START, SWEEP_START + SWEEP_LENGTH, css("--line"), band);
    for (const [from, to, colourName] of definition.zones(values)) {
      if (to <= lo || from >= hi) continue;
      ctx.globalAlpha = 0.55;
      drawArc(ctx, cx, cy, radius, angleFor(Math.max(from, lo), lo, hi), angleFor(Math.min(to, hi), lo, hi), css(colourName), band);
      ctx.globalAlpha = 1;
    }

    ctx.font = "11px system-ui, sans-serif";
    ctx.fillStyle = css("--muted");
    ctx.textBaseline = "middle";
    const { ticks, step } = niceTicks(lo, hi);
    const tickDigits = step < 1 ? (step < 0.1 ? 2 : 1) : 0;
    const labelRadius = radius + band * 0.5 + 6;
    for (const tick of ticks) {
      const angle = angleFor(tick, lo, hi);
      const cosine = Math.cos(angle);
      ctx.textAlign = cosine > 0.3 ? "left" : cosine < -0.3 ? "right" : "center";   // keep labels off the arc
      ctx.fillText(fmt(tick, tickDigits), cx + cosine * labelRadius, cy + Math.sin(angle) * labelRadius);
    }
    ctx.textAlign = "center";

    if (marker !== null && marker !== undefined) {      // tick across the band
      const angle = angleFor(marker, lo, hi);
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(angle) * (radius - band * 1.1), cy + Math.sin(angle) * (radius - band * 1.1));
      ctx.lineTo(cx + Math.cos(angle) * (radius + band * 1.1), cy + Math.sin(angle) * (radius + band * 1.1));
      ctx.strokeStyle = css("--text");
      ctx.lineWidth = 3;
      ctx.stroke();
    }

    if (value !== null && value !== undefined && !Number.isNaN(value)) {   // needle
      const angle = angleFor(value, lo, hi);
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(angle) * (radius - band), cy + Math.sin(angle) * (radius - band));
      ctx.strokeStyle = css("--accent");
      ctx.lineWidth = 3;
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(cx, cy, 5, 0, 2 * Math.PI);
    ctx.fillStyle = css("--text");
    ctx.fill();

    // The caption under the unit: a state message first, then "out of range", then the marker value.
    const state = rangeState(value, lo, hi);
    const stateNote = record && definition.note ? definition.note(record) : null;
    const note = stateNote || RANGE_NOTES[state] || null;
    ctx.fillStyle = state === "below" || state === "above" ? css("--bad") : css("--text");
    ctx.font = "600 20px system-ui, sans-serif";
    ctx.fillText(fmt(value, definition.digits), cx, cy + radius * 0.55);
    ctx.font = "11px system-ui, sans-serif";
    ctx.fillStyle = css("--muted");
    ctx.fillText(definition.unit, cx, cy + radius * 0.55 + 16);
    if (note) {
      ctx.fillStyle = css(note[1] === "bad" ? "--bad" : "--warn");
      ctx.fillText(note[0], cx, cy + radius * 0.55 + 31);
    } else if (marker !== null && marker !== undefined) {
      ctx.fillStyle = css("--muted");
      ctx.fillText(`${definition.markerLabel} ${fmt(marker, definition.digits)}`, cx, cy + radius * 0.55 + 31);
    }
    ctx.font = "600 12px system-ui, sans-serif";
    ctx.fillStyle = css("--text");
    ctx.fillText(definition.title, cx, 12);
  }

  function update(values, record) {
    for (const dial of dials) drawDial(dial, values, record);
  }

  return { init, update, rangeState, niceTicks };
})();

if (typeof module !== "undefined") module.exports = Gauges;     // lets the tests run the pure helpers under node
