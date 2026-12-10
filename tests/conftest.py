"""Yhteiset testiasetukset."""
import faulthandler
import os
from pathlib import Path

import pytest

TEST_TIMEOUT = 180      # s; jumittunut testi (esim. macOS-avainnippu CI:ssä) kirjoittaa pinon ja lopettaa ajon
_HANG = None


@pytest.fixture(autouse=True)
def _hang_guard(request):
    global _HANG
    if _HANG is None:
        _HANG = open(Path(os.environ.get("BMM_HANG_LOG", Path(__file__).parent.parent / "hang.txt")), "w")
    _HANG.write(f"[start] {request.node.nodeid}\n")
    _HANG.flush()
    faulthandler.dump_traceback_later(TEST_TIMEOUT, exit=True, file=_HANG)
    yield
    faulthandler.cancel_dump_traceback_later()
