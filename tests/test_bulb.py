import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pywizlight.exceptions import WizLightConnectionError

from wiz_room_control.bulb import Bulb, LightError, Settings


class SettingsTests(unittest.TestCase):
    def test_loads_target_and_key_path_from_local_config(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text('mac = "AA:BB:CC:DD:EE:FF"\nhost = "192.0.2.5"\n')
            settings = Settings.load(config)

        self.assertEqual(settings.host, "192.0.2.5")
        self.assertEqual(settings.mac, "aabbccddeeff")

    def test_invalid_target_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text('host = "example.test"\n')
            with self.assertRaisesRegex(LightError, "IPv4"):
                Settings.load(config)


class BulbTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mac = "aabbccddeeff"
        self.pilot = {"mac": self.mac, "state": True, "dimming": 54, "temp": 2700}
        self.transport = AsyncMock()
        self.settings = Settings(host="192.0.2.5", mac=self.mac)
        self.enterContext(patch.object(Settings, "signing_key", return_value=None))
        self.discovery = self.enterContext(
            patch(
                "wiz_room_control.bulb.discovery.discover_lights",
                new_callable=AsyncMock,
            )
        )
        self.enterContext(
            patch("wiz_room_control.bulb.wizlight", return_value=self.transport)
        )

    def replies(self, *replies):
        self.transport.send.side_effect = [{"result": reply} for reply in replies]

    async def test_reports_state_of_expected_bulb(self):
        self.replies(self.pilot)
        state = await Bulb(self.settings).read()

        self.assertTrue(state.on)
        self.assertEqual(state.brightness, 54)
        self.assertEqual(state.temperature, 2700)
        self.transport.async_close.assert_awaited_once()

    async def test_handles_malformed_state_response(self):
        self.replies([self.pilot])
        with self.assertRaisesRegex(LightError, "did not report its state"):
            await Bulb(self.settings).read()

    async def test_power_write_is_verified_with_a_read(self):
        self.replies(self.pilot, {"success": True}, dict(self.pilot, state=False))
        state = await Bulb(self.settings).change(state=False)

        self.assertFalse(state.on)
        self.assertEqual(
            self.transport.send.await_args_list[1].args[0],
            {"method": "setPilot", "params": {"state": False}},
        )

    async def test_brightness_adjustment_does_not_send_power_setting(self):
        self.replies(self.pilot, {"success": True}, dict(self.pilot, dimming=70))
        state = await Bulb(self.settings).change(dimming=70)

        self.assertEqual(state.brightness, 70)
        self.assertEqual(
            self.transport.send.await_args_list[1].args[0],
            {"method": "setState", "params": {"dimming": 70}},
        )

    async def test_never_writes_to_a_different_bulb(self):
        self.replies(dict(self.pilot, mac="001122334455"))
        with self.assertRaisesRegex(LightError, "different bulb"):
            await Bulb(self.settings).change(state=False)
        self.transport.send.assert_awaited_once()

    async def test_rejected_change_reports_error(self):
        self.replies(self.pilot, {"success": False})
        with self.assertRaisesRegex(LightError, "rejected"):
            await Bulb(self.settings).change(state=False)

    async def test_signing_rejection_explains_the_key(self):
        self.transport.send.side_effect = [
            {"result": self.pilot},
            WizLightConnectionError(
                "Error recieved: {'code': -32605, 'message': 'Security error'}"
            ),
        ]
        with self.assertRaisesRegex(LightError, "signing key"):
            await Bulb(self.settings).change(state=False)

    async def test_selects_only_the_configured_bulb_after_discovery(self):
        self.discovery.return_value = [
            SimpleNamespace(mac="001122334455", ip="192.0.2.3"),
            SimpleNamespace(mac=self.mac, ip="192.0.2.5"),
        ]
        self.replies(self.pilot)

        state = await Bulb(Settings(mac=self.mac)).read()

        self.assertTrue(state.on)
        self.discovery.assert_awaited_once()

    async def test_multiple_bulbs_require_an_explicit_target(self):
        self.discovery.return_value = [
            SimpleNamespace(mac="001122334455", ip="192.0.2.3"),
            SimpleNamespace(mac=self.mac, ip="192.0.2.5"),
        ]
        with self.assertRaisesRegex(LightError, "multiple"):
            await Bulb(Settings()).read()
        self.transport.send.assert_not_called()
