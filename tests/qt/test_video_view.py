import pytest
from PySide6.QtCore import QRect, QSize
from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.ui.widgets.video_view import VideoView, fit_rect
from observatorio.video.frame_slot import Frame


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        (QSize(1920, 1080), QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1080)),
        (QSize(1920, 1080), QRect(0, 0, 1000, 1000), QRect(0, 219, 1000, 562)),
        (QSize(1080, 1920), QRect(0, 0, 1000, 1000), QRect(219, 0, 562, 1000)),
        (QSize(0, 0), QRect(0, 0, 100, 100), QRect(0, 0, 100, 100)),
    ],
)
def test_fit_rect_letterboxes_preserving_aspect(
    source: QSize, target: QRect, expected: QRect
) -> None:
    assert fit_rect(source, target) == expected


def test_poll_picks_up_new_frames_and_paints(qtbot: QtBot) -> None:
    current: list[Frame | None] = [None]
    view = VideoView(lambda: current[0])
    qtbot.addWidget(view)
    view.resize(320, 240)
    view.show()

    view.poll()
    assert view.current_frame is None

    current[0] = make_frame(1)
    view.poll()
    assert view.current_frame is current[0]

    view.set_hud_lines(["LIVE", "Video: 24.0 FPS"])
    assert not view.grab().isNull()
