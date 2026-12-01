import tkinter as tk
import unittest
from dataclasses import replace
from time import monotonic, sleep
from unittest.mock import AsyncMock, patch

from wiz_room_control.bulb import LightState, Settings
from wiz_room_control.window import RoomWindow


class RoomWindowTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.bulb = AsyncMock()
        self.light = LightState(True, 40, None, 2700, 0)
        self.bulb.read.return_value = self.light

        async def change(dimming):
            return replace(self.light, brightness=dimming)

        self.bulb.change.side_effect = change
        self.enterContext(patch.object(Settings, "load", return_value=Settings()))
        self.enterContext(patch("wiz_room_control.window.Bulb", return_value=self.bulb))
        self.app = RoomWindow(self.root)
        self.addCleanup(self.app.close)
        self.root.deiconify()
        self.wait_for(lambda: self.app.state == self.light)

    def wait_for(self, predicate, seconds=3):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            self.root.update()
            result = predicate()
            if result:
                return result
            sleep(0.01)
        self.fail("The window did not reach the expected state.")

    def test_drag_stays_interactive_during_pause_and_sends_final_value(self):
        slider = self.app.section_controls[0]
        width = slider.winfo_width()
        y = slider.winfo_height() // 2
        thumb = next(
            x for x in range(width) if slider.identify(x, y).endswith("slider")
        )
        slider.event_generate("<ButtonPress-1>", x=thumb, y=y)
        slider.event_generate("<B1-Motion>", x=width // 2, y=y)
        deadline = monotonic() + 0.4
        self.wait_for(lambda: monotonic() >= deadline)

        self.bulb.change.assert_not_awaited()
        self.assertFalse(slider.instate(["disabled"]))
        final = width * 3 // 4
        slider.event_generate("<B1-Motion>", x=final, y=y)
        expected = round(slider.get())
        self.assertEqual(self.app.brightness_label.cget("text"), f"{expected}%")
        slider.event_generate("<ButtonRelease-1>", x=final, y=y)

        self.wait_for(lambda: self.app.state.brightness == expected)
        self.bulb.change.assert_awaited_once_with(dimming=expected)

    def test_showing_the_window_again_reads_fresh_state(self):
        updated = replace(self.light, brightness=75)
        self.bulb.read.assert_awaited_once()
        self.root.withdraw()
        self.root.update()
        self.bulb.read.return_value = updated
        self.root.deiconify()

        self.wait_for(lambda: self.app.state == updated)
        self.assertEqual(self.bulb.read.await_count, 2)
        self.assertEqual(self.app.brightness_label.cget("text"), "75%")
