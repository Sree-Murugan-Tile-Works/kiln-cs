# Duct Studio: the owner's requests, cleaned up

The owner's prompts for Duct Studio, rewritten to be clear and in a logical order, kept so the
brief can be reused (for example to restart the tool, or to brief someone else). Original wording
was informal; nothing was added to the requirements. Recorded 2026-12-07.

## Goal

Build a tool that lets the owner **watch a three.js model being built while instructing Claude by
selecting faces on it**, so the duct and its other parts can be described precisely, with their
geometry and dimensions. When the three.js model is final, move it to **Fusion 360**.

## What the model must describe

- The exhaust duct and the other parts around it, with their geometry.
- Dimensions that the owner specifies, carried through into the three.js model and on to Fusion 360.
- Materials: some parts are **metal**, the rest are **brick-built**. The two must look different and
  be identifiable.

## What the tool must do

1. **3D render** of the model in three.js with proper controls to move around and look at
   different things (orbit, pan, zoom, view presets).
2. **Top view and side view** of the same model, shown alongside the 3D view.
3. **See inside the duct**: controls to look inside the parts (section cuts, transparency, a view
   from inside the duct).
4. **Face selection**: the owner can select faces on the model, and Claude receives which faces.
5. **Sketch on faces**: the owner can make a rough sketch on a selected face (and similar
   markup), and Claude receives it.
6. **Chat box inside the GUI**: the owner and Claude talk there; what the owner types comes back to
   Claude and is used to modify the three.js model.
7. **Live view**: the owner sees the three.js model as it is being built and changed.
8. **Dimensions** shown on the model, taken from what the owner specifies.
9. **Export to Fusion 360** once the model is final.

## How the work should be done

- Make a **build plan for the tooling first** (done: `project/duct-studio-plan.md`).
- Then build the whole tool, in stages: **one commit per stage, run the tests at each stage**.
- When it is built, **start the tool and open it** for the owner.

## Later instructions

- The tool is good. **Remove the placeholder model**: the owner will enter all the data from
  scratch, re-describing the parts. The tool therefore ships with an empty model.
- **Keep the owner's prompts, cleaned up** (this file).
- Start the tool once it is ready.

## Working agreements that apply (from the project rules)

- Explain what will change, and which files, before editing; wait for the go-ahead.
- Commit messages in the imperative, with the co-author line.
- Write tests; test on the dev machine first; hardware (here: Fusion 360) last.
