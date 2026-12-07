"""Plan 5, stage J1: in the owner's model the track's hole faces the tunnel's +x side, 180 mm from its start."""
from pathlib import Path

from duct_studio.geometry import build_model
from duct_studio.spec import load_spec

MODEL = Path(__file__).resolve().parents[2] / "duct_studio" / "model" / "duct.yaml"


def test_hole_spans_y_180_to_1010_and_runs_from_the_tunnel_face_into_the_track():
    model = build_model(load_spec(MODEL))
    dims = {d["label"]: d for p in model["parts"] for d in p["dimensions"] if d["id"].startswith("brick_track/tunnel_opening")}
    width = dims["opening W"]
    assert sorted([width["p0"][1], width["p1"][1]]) == [180.0, 1010.0]
    depth = dims["opening depth"]
    assert sorted([depth["p0"][0], depth["p1"][0]]) == [600.0, 750.0]   # tunnel outside face x=600 to the track inside x=750


def test_track_touches_the_tunnel_side_face():
    spec = load_spec(MODEL)
    track = next(p for p in spec.parts if p.id == "brick_track")
    tunnel = next(p for p in spec.parts if p.id == "tunnel")
    tunnel_outer_x = tunnel.inside_size[0] / 2 + tunnel.wall
    track_outer_x = track.origin[0] - track.inside_size[0] / 2 - track.wall
    assert track_outer_x == tunnel_outer_x
