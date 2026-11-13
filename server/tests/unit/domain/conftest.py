from __future__ import annotations

import pytest

from tests.unit.domain.fabrica import Terminal, montar_terminal


@pytest.fixture
def t() -> Terminal:
    return montar_terminal()
