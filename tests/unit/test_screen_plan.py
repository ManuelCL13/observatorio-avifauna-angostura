from observatorio.ui.screen_manager import DisplayMode, ScreenInfo, ScreenPlan, plan_screens

ASUS = ScreenInfo("VG27AQ5A", 2560, 1440, primary=True)
SMALL = ScreenInfo("Mi Monitor", 1920, 1080, primary=False)
PROJECTOR = ScreenInfo("Proyector", 3840, 2160, primary=False)
TOUCH = ScreenInfo("Touch 24", 1920, 1080, primary=False)


def test_no_screens_falls_back_to_split() -> None:
    assert plan_screens([]) == ScreenPlan(DisplayMode.SPLIT, 0)


def test_single_screen_uses_the_split_layout() -> None:
    assert plan_screens([ASUS]) == ScreenPlan(DisplayMode.SPLIT, 0)


def test_two_screens_put_the_console_on_the_primary_by_default() -> None:
    assert plan_screens([ASUS, SMALL]) == ScreenPlan(DisplayMode.DUAL, console=0, wall=1)


def test_configured_touch_screen_gets_the_console() -> None:
    assert plan_screens([ASUS, SMALL], "Mi Monitor") == ScreenPlan(
        DisplayMode.DUAL, console=1, wall=0
    )


def test_unknown_touch_screen_name_falls_back_to_the_primary() -> None:
    # ASUS (index 1) is the primary screen.
    assert plan_screens([SMALL, ASUS], "No existe") == ScreenPlan(
        DisplayMode.DUAL, console=1, wall=0
    )


def test_video_goes_to_the_largest_remaining_screen() -> None:
    plan = plan_screens([TOUCH, SMALL, PROJECTOR], "Touch 24")

    assert plan == ScreenPlan(DisplayMode.DUAL, console=0, wall=2)


def test_touch_screen_alone_still_splits() -> None:
    assert plan_screens([TOUCH], "Touch 24") == ScreenPlan(DisplayMode.SPLIT, 0)


def test_identically_named_monitors_pick_the_first_match() -> None:
    twin = ScreenInfo("Mi Monitor", 1920, 1080, primary=False)

    assert plan_screens([ASUS, SMALL, twin], "Mi Monitor").console == 1


def test_swapped_exchanges_console_and_video_screens() -> None:
    plan = plan_screens([ASUS, SMALL], swapped=True)

    assert plan == ScreenPlan(DisplayMode.DUAL, console=1, wall=0)


def test_swapped_does_nothing_with_a_single_screen() -> None:
    assert plan_screens([ASUS], swapped=True) == ScreenPlan(DisplayMode.SPLIT, 0)
