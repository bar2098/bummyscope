import moderngl
import pytest

from bummyscope.params import ParamState


@pytest.fixture(scope="session")
def ctx():
    c = moderngl.create_standalone_context(require=330)
    yield c
    c.release()


@pytest.fixture
def state():
    """Starts from demo patch 2 (moving plasma) so renders have content."""
    from bummyscope.patches import PRESETS
    s = ParamState()
    s.update(PRESETS[1])
    return s


@pytest.fixture
def init_state():
    return ParamState()


@pytest.fixture
def renderer(ctx, state):
    from bummyscope.renderer import Renderer
    return Renderer(ctx, state)
