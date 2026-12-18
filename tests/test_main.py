import pytest
from PIL import Image

from main import openProjectsFromArguments
from utils.controllers.appController import AppController
from .fixtures import make_pixel_art


@pytest.fixture
def savedProjectPath(tmp_path):
    imagePath = tmp_path / "sprite.png"
    Image.fromarray(make_pixel_art()).save(imagePath)
    path = tmp_path / "saved.pap"
    AppController().newProjectFromImage(str(imagePath)).project.save(str(path))
    return str(path)


def test_opens_each_pap_argument_and_ignores_the_rest(savedProjectPath, tmp_path):
    app = AppController()

    openProjectsFromArguments(app, [savedProjectPath, str(tmp_path / "sprite.png"), "--flag"])

    assert len(app.projectControllers) == 1
    assert app.activeController.project.name == "saved"


def test_a_bad_pap_warns_instead_of_raising(monkeypatch, tmp_path):
    badPath = tmp_path / "broken.pap"
    badPath.write_bytes(b"not a zip")
    warnings = []
    monkeypatch.setattr("main.QMessageBox.warning", lambda *args: warnings.append(args))
    app = AppController()

    openProjectsFromArguments(app, [str(badPath)])

    assert app.projectControllers == []
    assert len(warnings) == 1
