"""The imported metal tunnel in a real Chrome: it is drawn at the brick tunnel's end and the page logs no errors."""
import pytest
import yaml

from duct_studio.server import SPEC_FILE, create_app
from tests.duct_studio.conftest import count_colours, open_page, serve
from tests.duct_studio.test_imports import IMPORT, PART


@pytest.fixture
def import_page(browser, tmp_path):
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    spec = {"name": "With the metal tunnel", "units": "mm", "parts": [{**PART, "length": 3000}], "imports": [IMPORT]}
    (model_dir / SPEC_FILE).write_text(yaml.safe_dump(spec), encoding="utf-8")
    app = create_app(model_dir=model_dir, state_dir=tmp_path / "state")
    server = serve(app)
    context, pg, errors = open_page(browser, app)
    yield pg
    context.close()
    server.shutdown()
    assert not errors, f"JavaScript errors: {errors}"


def test_the_metal_tunnel_is_in_the_scene_at_the_end_of_the_brick_tunnel(import_page):
    pg = import_page
    assert pg.evaluate("[...window.duct.world.imports.keys()]") == ["metal"]
    group = "window.duct.world.imports.get('metal')"
    assert pg.evaluate(f"{group}.children.length") >= 4                       # shell, strips, two end lines
    assert pg.evaluate(f"{group}.userData.attach.start.point_mm") == [0, 3000, 525]       # the centre line, half the 1060 outside less the wall above the floor
    assert pg.evaluate(f"{group}.userData.importId") == "metal"
    # drawn in the model's metal material (the same object the metal parts use), not Scan Studio's orange overlay
    assert pg.evaluate(f"{group}.children[0].material === window.duct.world.materials.get('metal')") is True
    assert pg.evaluate(f"{group}.children[0].material.color.getHexString()") == "8e9aa7"


def test_the_view_draws_the_model_and_the_box_covers_both_tunnels(import_page):
    pg = import_page
    pg.wait_for_timeout(500)
    assert count_colours(pg, "#view-main") > 5000
    size = pg.evaluate("(b => [b.max.x - b.min.x, b.max.y - b.min.y, b.max.z - b.min.z])(window.duct.world.box())")
    assert max(size) > 8.5          # metres in the scene: the brick part (3 m) plus the metal tunnel (6 m)
