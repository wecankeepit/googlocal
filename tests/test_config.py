"""Where the data and the database are is said by three variables and nothing else."""
import os
import subprocess
import sys

SHOW = "from googlocal import config as c; print(c.DATA_ROOT, c.DATABASE, c.ZONE, sep='\\n')"


def _config(**env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GOOGLOCAL_")}
    return subprocess.run([sys.executable, "-c", SHOW], env={**clean, **env},
                          capture_output=True, text=True, check=False)


def test_the_defaults():
    out = _config(HOME="/home/sam").stdout.split("\n")
    assert out[:3] == ["/home/sam/googlocal-data", "dbname=googlocal", "UTC"]


def test_each_variable_is_used():
    out = _config(GOOGLOCAL_DATA="/data", GOOGLOCAL_DB="postgresql:///other",
                  GOOGLOCAL_ZONE="Europe/Paris").stdout.split("\n")
    assert out[:3] == ["/data", "postgresql:///other", "Europe/Paris"]


def test_a_zone_that_does_not_exist_is_refused():
    """The name goes into SQL, so nothing but a real zone may pass."""
    for bad in ("Mars/Olympus", "UTC'; drop table mail_message; --"):
        assert _config(GOOGLOCAL_ZONE=bad).returncode != 0
