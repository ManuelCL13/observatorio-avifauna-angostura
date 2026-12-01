from observatorio.app import drop_opencv_qt_overrides


def test_drops_qt_paths_that_opencv_points_at_its_bundled_qt() -> None:
    site = "/home/nano/Observatorio/python/lib/python3.12/site-packages"
    env = {
        "QT_QPA_PLATFORM_PLUGIN_PATH": f"{site}/cv2/qt/plugins",
        "QT_QPA_FONTDIR": f"{site}/cv2/qt/fonts",
        "PATH": "/usr/bin",
    }

    assert drop_opencv_qt_overrides(env) == ["QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"]
    assert env == {"PATH": "/usr/bin"}


def test_keeps_qt_paths_chosen_by_the_user() -> None:
    chosen = {"QT_QPA_FONTDIR": r"C:\Windows\Fonts", "QT_QPA_PLATFORM_PLUGIN_PATH": "/opt/qt6"}
    env = dict(chosen)

    assert drop_opencv_qt_overrides(env) == []
    assert env == chosen
