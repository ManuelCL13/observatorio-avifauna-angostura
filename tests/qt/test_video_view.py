import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSize
from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.ui.widgets.video_view import Overlay, OverlayBox, VideoView, fit_rect, map_box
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


def test_map_box_scales_frame_pixels_into_the_drawn_area() -> None:
    box = OverlayBox(100, 50, 300, 150, "Ave")
    # 1000x500 frame drawn at half size, offset by (10, 20)
    rect = map_box(box, QSize(1000, 500), QRect(10, 20, 500, 250))

    assert rect == QRectF(60, 45, 100, 50)


def make_view(qtbot: QtBot, frame: Frame) -> VideoView:
    view = VideoView(lambda: frame, box_max_age_s=0.5)
    qtbot.addWidget(view)
    view.resize(320, 240)
    view.show()
    view.poll()
    return view


def test_boxes_from_a_recent_frame_are_drawn(qtbot: QtBot) -> None:
    view = make_view(qtbot, make_frame(10, timestamp=100.3))
    boxes = [OverlayBox(1, 1, 20, 20, "Ave 91% #1")]

    view.set_overlay(Overlay(frame_timestamp=100.0, boxes=boxes))

    assert view.visible_boxes() == boxes
    assert not view.grab().isNull()


def test_stale_boxes_are_hidden(qtbot: QtBot) -> None:
    view = make_view(qtbot, make_frame(10, timestamp=105.0))

    view.set_overlay(Overlay(frame_timestamp=100.0, boxes=[OverlayBox(1, 1, 20, 20, "Ave")]))

    assert view.visible_boxes() == []


def test_tiny_boxes_get_a_finger_sized_hit_area(qtbot: QtBot) -> None:
    view = make_view(qtbot, make_frame(1, timestamp=1.0))  # 64x48 frame shown in 320x240
    tiny = OverlayBox(30, 20, 31, 21, "Ave", "bird")  # 1x1 px in the frame (5x5 on screen)
    view.set_overlay(Overlay(1.0, [tiny]))
    centre = map_box(tiny, QSize(64, 48), fit_rect(QSize(64, 48), view.rect())).center()

    assert view.box_at(centre) is tiny
    assert view.box_at(centre + QPointF(15, 0)) is tiny  # within the 44 px target
    assert view.box_at(centre + QPointF(40, 0)) is None


def test_overlapping_boxes_pick_the_smallest(qtbot: QtBot) -> None:
    view = make_view(qtbot, make_frame(1, timestamp=1.0))
    big = OverlayBox(0, 0, 64, 48, "Ave", "big")
    small = OverlayBox(20, 15, 40, 35, "Ave", "small")
    view.set_overlay(Overlay(1.0, [big, small]))
    centre = map_box(small, QSize(64, 48), fit_rect(QSize(64, 48), view.rect())).center()

    hit = view.box_at(centre)
    assert hit is not None
    assert hit.class_name == "small"
