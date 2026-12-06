import os
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def evidence_dir(tmp_path_factory):
    destination = os.environ.get("MISBOUND_SCOPELAB_OUT")
    if destination is not None:
        return Path(destination)
    return tmp_path_factory.mktemp("scopelab-evidence")
