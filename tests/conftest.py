import os
import sys
import pytest
from unittest.mock import patch, MagicMock

# Ensure the macast package is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


@pytest.fixture
def tmp_setting_dir(tmp_path, monkeypatch):
    """Create a temporary SETTING_DIR with renderer/ and protocol/ subdirs."""
    setting_dir = tmp_path / "Macast"
    setting_dir.mkdir()
    (setting_dir / "renderer").mkdir()
    (setting_dir / "protocol").mkdir()
    monkeypatch.setattr("macast.protocol.SETTING_DIR", str(setting_dir))
    return setting_dir


@pytest.fixture
def handler(tmp_setting_dir):
    """Create a Handler instance with mocked CherryPy dependencies."""
    with patch("macast.protocol.load_xml", return_value="<html>mock</html>"), \
         patch("macast.protocol.XMLPath") as mock_xml_path:
        mock_xml_path.SETTING_PAGE.value = "/dev/null"
        from macast.protocol import Handler
        h = Handler()
        yield h


@pytest.fixture
def mock_cherrypy_publish():
    """Mock cherrypy.engine.publish to prevent real CherryPy side effects."""
    with patch("macast.protocol.cherrypy.engine") as mock_engine:
        mock_engine.publish = MagicMock()
        yield mock_engine.publish


@pytest.fixture
def mock_setting_restart():
    """Mock Setting.restart to prevent actual service restart."""
    with patch("macast.protocol.Setting.restart") as mock_restart:
        yield mock_restart
