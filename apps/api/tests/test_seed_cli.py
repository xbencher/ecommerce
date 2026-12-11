import os
import subprocess
import sys

from tests.conftest import BASE_ENV, PRODUCTION_ENV


def test_seed_refuses_production() -> None:
    env = {**os.environ, **BASE_ENV, **PRODUCTION_ENV}
    result = subprocess.run(
        [sys.executable, "-m", "commerce_api.seed"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 1
    assert "seed.refused" in result.stdout
