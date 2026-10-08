import numpy as np

from observatorio.vision.fake_detector import FLYING_TRACK_ID, PERCHED_TRACK_ID, FakeDetector


def test_emits_a_moving_and_a_perched_bird_inside_the_frame() -> None:
    detector = FakeDetector()
    detector.load()
    image = np.zeros((480, 640, 3), dtype=np.uint8)

    first = {d.track_id: d for d in detector.track(image)}
    for _ in range(29):
        detector.track(image)
    later = {d.track_id: d for d in detector.track(image)}

    assert set(first) == {FLYING_TRACK_ID, PERCHED_TRACK_ID}
    assert later[FLYING_TRACK_ID].x1 != first[FLYING_TRACK_ID].x1
    assert later[PERCHED_TRACK_ID] == first[PERCHED_TRACK_ID]
    for d in first.values():
        assert 0 <= d.x1 < d.x2 <= 640
        assert 0 <= d.y1 < d.y2 <= 480
