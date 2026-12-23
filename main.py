import faulthandler
import os
import sys

# Native crashes (an access violation inside a C extension) otherwise end
# the process without a trace. The built app has no console, so its stderr
# is a per-process file in %TEMP% (--force-stderr-spec in
# pysidedeploy.spec) - at module level so the mesh worker process, which
# re-imports this file, gets it too. stderr is None under pythonw.
if sys.stderr is not None:
    faulthandler.enable()

from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QMessageBox
from splash import SplashScreen
# utils is imported inside main(), once the splash screen is up: it pulls
# in numpy, scipy and trimesh, which take seconds to load.


def openProjectsFromArguments(appController, arguments, parent=None):
    """Opens every *.pap path in `arguments` as its own tab - how a .pap
    double-clicked in Explorer reaches the app (the installer registers
    `Plate-A-Pixel.exe "%1"` as the .pap open command). Anything else is ignored. A
    file that fails to load gets a warning, not a crash, so one bad file
    can't stop the app from starting."""
    for path in arguments:
        if not path.lower().endswith(".pap"):
            continue
        try:
            appController.openProject(path)
        except Exception as e:
            QMessageBox.warning(parent, "Couldn't open project", f"{path}\n\n{e}")


def loadLibraries(splash):
    """Imports the slow libraries one at a time, moving the splash
    screen's bar after each. The fractions are roughly each one's share of
    a cold start. utils would import them all anyway - this only splits the
    wait up."""
    import numpy
    splash.setProgress(0.12)
    import scipy.sparse
    splash.setProgress(0.3)
    import scipy.spatial
    splash.setProgress(0.45)
    import scipy.optimize
    splash.setProgress(0.55)
    import trimesh
    splash.setProgress(0.8)
    import OpenGL.GL
    splash.setProgress(0.85)
    import utils
    splash.setProgress(0.9)


def main():
    # One of Qt's pixels is one art pixel, two of the screen's: every size in the
    # app is in art pixels, and nothing Qt lays out or scrolls by itself can land
    # half way through one. Has to be set before the QApplication is made.
    os.environ["QT_SCALE_FACTOR"] = "2"

    # MeshElement's shaders are GLSL 150 (GL 3.2) - without requesting that
    # explicitly, the context Qt creates is whatever the platform/driver
    # defaults to, which isn't guaranteed to satisfy that version on every
    # vendor. Must be set before the QApplication is constructed (Qt only
    # reads the default format when it creates the first native GL context).
    glFormat = QSurfaceFormat()
    glFormat.setVersion(3, 2)
    glFormat.setProfile(QSurfaceFormat.CoreProfile)
    glFormat.setDepthBufferSize(24)
    QSurfaceFormat.setDefaultFormat(glFormat)

    app = QApplication(sys.argv)

    splash = SplashScreen()
    splash.show()
    splash.setProgress(0.0)
    loadLibraries(splash)
    from utils import (
        AppController, AppWindow, CanvasArea, ExportDialog, LayerCanvasArtist, MeshElement,
    )

    appController = AppController()
    window = AppWindow(appController)
    window.setCanvasArea(CanvasArea(appController, theme=window.theme))
    window.setLayerCanvasArea(CanvasArea(appController, theme=window.theme, artistClass=LayerCanvasArtist))
    window.setMeshElement(MeshElement(theme=window.theme))

    def openExportDialog():
        controller = appController.activeController
        if controller is None:
            return
        ExportDialog(controller, theme=window.theme, parent=window).exec()

    window.setExportHandler(openExportDialog)
    splash.finish()
    window.show()
    splash.close()
    # app.arguments(), not sys.argv: Qt strips its own options from it.
    openProjectsFromArguments(appController, app.arguments()[1:], parent=window)

    sys.exit(app.exec())


if __name__ == "__main__":
    # Required for ProjectController's mesh-computation process pool: on
    # Windows and macOS, multiprocessing's "spawn" start method re-imports
    # this file as __main__ in every worker process. Without this guard,
    # each worker would re-run the whole app (a second QApplication, a
    # second window) instead of just importing computeMeshData.
    # freeze_support(): in a frozen build a worker is the exe run with
    # multiprocessing's arguments - this turns that run into the worker
    # and exits before main(). A no-op when run from source.
    import multiprocessing
    multiprocessing.freeze_support()
    main()
