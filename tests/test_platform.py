from sn123_mantis_miner.deployment.platform import (
    is_linux,
    is_linux_vps_target,
    python_version_ok,
    recommended_pip_extras,
)


def test_python_version_ok_on_current_interpreter():
    assert python_version_ok() is True


def test_recommended_pip_extras_linux_target():
    assert recommended_pip_extras() == "live,linux,dev"


def test_is_linux_vps_target_amd64(monkeypatch):
    monkeypatch.setattr("sn123_mantis_miner.deployment.platform.sys.platform", "linux")
    monkeypatch.setattr("sn123_mantis_miner.deployment.platform.platform.machine", lambda: "x86_64")
    assert is_linux_vps_target() is True


def test_is_linux():
    assert isinstance(is_linux(), bool)
