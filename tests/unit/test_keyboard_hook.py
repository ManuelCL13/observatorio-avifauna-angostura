import pytest

from observatorio.kiosk.keyboard_hook import (
    VK_ESCAPE,
    VK_F4,
    VK_LWIN,
    VK_RWIN,
    VK_SPACE,
    VK_TAB,
    should_block,
)

VK_A, VK_RETURN, VK_BACK = 0x41, 0x0D, 0x08


@pytest.mark.parametrize(
    ("vk", "alt", "ctrl"),
    [
        (VK_LWIN, False, False),  # Start menu, Win+D, Win+Tab...
        (VK_RWIN, False, False),
        (VK_TAB, True, False),  # Alt+Tab
        (VK_ESCAPE, True, False),  # Alt+Esc
        (VK_F4, True, False),  # Alt+F4
        (VK_SPACE, True, False),  # window menu
        (VK_ESCAPE, False, True),  # Ctrl+Esc (and Ctrl+Shift+Esc, the Task Manager)
    ],
)
def test_keys_that_leave_the_kiosk_are_blocked(vk: int, alt: bool, ctrl: bool) -> None:
    assert should_block(vk, alt, ctrl)


@pytest.mark.parametrize(
    ("vk", "alt", "ctrl"),
    [
        (VK_A, False, False),
        (VK_TAB, False, False),  # moving between admin form fields
        (VK_RETURN, False, False),
        (VK_BACK, False, True),
        (VK_ESCAPE, False, False),
        (VK_F4, False, False),
    ],
)
def test_ordinary_typing_still_works(vk: int, alt: bool, ctrl: bool) -> None:
    assert not should_block(vk, alt, ctrl)
