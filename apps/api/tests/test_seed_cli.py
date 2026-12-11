import os
import subprocess
import sys

from tests.conftest import BASE_ENV


def test_seed_refuses_production() -> None:
    env = {
        **os.environ,
        **BASE_ENV,
        "ENVIRONMENT": "production",
        "CORS_ALLOWED_ORIGINS": "https://shop.example.com",
    }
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
