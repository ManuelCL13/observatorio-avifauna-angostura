import threading

from fakes import make_frame, make_image
from observatorio.video.frame_slot import LatestFrameSlot, to_qimage


def test_empty_slot_returns_none() -> None:
    assert LatestFrameSlot().latest() is None


def test_latest_frame_wins() -> None:
    slot = LatestFrameSlot()
    slot.put(make_frame(1))
    slot.put(make_frame(2))

    latest = slot.latest()
    assert latest is not None
    assert latest.index == 2


def test_clear_empties_slot() -> None:
    slot = LatestFrameSlot()
    slot.put(make_frame(1))
    slot.clear()

    assert slot.latest() is None


def test_qimage_is_independent_copy_of_numpy_buffer() -> None:
    image = make_image(10)
    qimage = to_qimage(image)
    image[:] = 200

    assert (qimage.width(), qimage.height()) == (image.shape[1], image.shape[0])
    assert qimage.pixelColor(0, 0).red() == 10


def test_concurrent_writers_and_readers() -> None:
    slot = LatestFrameSlot()
    errors: list[BaseException] = []

    def write(start: int) -> None:
        for i in range(start, start + 200):
            slot.put(make_frame(i))

    def read() -> None:
        try:
            for _ in range(400):
                frame = slot.latest()
                assert frame is None or frame.index >= 0
        except BaseException as exc:  # pragma: no cover - only on failure
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(n * 1000,)) for n in range(3)]
    threads += [threading.Thread(target=read) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert slot.latest() is not None
