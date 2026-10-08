"""Design tokens: the only place where colors and sizes are defined (WCAG 2.1 AA).

Phase 4 extends this with the full palette, typography and touch-target sizes.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

VIDEO_BACKGROUND = QColor(0, 0, 0)

# Debug HUD: white on 67 % black keeps > 4.5:1 contrast over any video content.
HUD_BACKGROUND = QColor(0, 0, 0, 170)
HUD_FOREGROUND = QColor(255, 255, 255)
HUD_FONT_PX = 18
