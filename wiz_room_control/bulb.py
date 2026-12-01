"""Read and change the state of one WiZ bulb on the local network."""

import asyncio
import os
import re
import tomllib
from dataclasses import dataclass
from ipaddress import IPv4Address
from pathlib import Path

from pywizlight import discovery, wizlight
from pywizlight.exceptions import (
    WizLightConnectionError,
    WizLightError,
    WizLightMethodNotFound,
)


class LightError(Exception):
    """An error that the desktop app can display."""


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


@dataclass(frozen=True)
class Settings:
    host: str | None = None
    mac: str | None = None
    broadcast: str = "255.255.255.255"
    signing_key_file: Path | None = None

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or config_home() / "wiz-room-control" / "config.toml"
        try:
            with path.open("rb") as config:
                data = tomllib.load(config)
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as error:
            raise LightError(
                "Cannot read config.toml. Check the file and restart the app."
            ) from error

        values = {}
        for name in ("host", "mac", "broadcast", "signing_key_file"):
            if name in data:
                if not isinstance(data[name], str) or not data[name].strip():
                    raise LightError(
                        f"Set {name} to a non-empty string in config.toml."
                    )
                values[name] = data[name].strip()

        for name in ("host", "broadcast"):
            if name in values:
                try:
                    values[name] = str(IPv4Address(values[name]))
                except ValueError as error:
                    raise LightError(
                        f"Set {name} to an IPv4 address in config.toml."
                    ) from error
        if "mac" in values:
            values["mac"] = normalize_mac(values["mac"])
            if not re.fullmatch(r"[0-9a-f]{12}", values["mac"]):
                raise LightError("Set mac to the bulb's MAC address in config.toml.")
        if "signing_key_file" in values:
            try:
                key_path = Path(values["signing_key_file"]).expanduser()
            except RuntimeError as error:
                raise LightError("Check signing_key_file in config.toml.") from error
            values["signing_key_file"] = path.parent / key_path

        return cls(**values)

    def signing_key(self) -> str | None:
        path = (
            self.signing_key_file
            or Path.home() / ".config" / "wiz-room" / "signing-key"
        )
        try:
            key = path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            if self.signing_key_file is None:
                return None
            raise LightError("Cannot find the WiZ signing key file.") from None
        except (OSError, ValueError) as error:
            raise LightError("Cannot read the WiZ signing key file.") from error
        if not re.fullmatch(r"[0-9a-fA-F]{32}", key):
            raise LightError("The WiZ key must contain 32 hexadecimal characters.")
        return key


def normalize_mac(mac: str) -> str:
    return mac.lower().replace(":", "").replace("-", "")


@dataclass(frozen=True)
class LightState:
    on: bool
    brightness: int | None
    rgb: tuple[int, int, int] | None
    temperature: int | None
    scene: int


class Bulb:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.host = settings.host
        self.mac = settings.mac

    async def read(self, *, rediscover: bool = False) -> LightState:
        if rediscover:
            self.host = self.settings.host
        return await self._exchange({})

    async def change(self, **params: int | bool) -> LightState:
        return await self._exchange(params)

    async def _find_host(self) -> str:
        if self.host:
            return self.host
        bulbs = await discovery.discover_lights(
            broadcast_space=self.settings.broadcast, wait_time=3
        )
        matches = [
            bulb
            for bulb in bulbs
            if self.mac is None or normalize_mac(bulb.mac) == self.mac
        ]
        if not matches:
            raise LightError(
                "Bulb not found. Check its power and your Wi-Fi, then select Refresh."
            )
        if len(matches) > 1:
            raise LightError(
                "Found multiple bulbs. Set host or mac in config.toml, then restart."
            )
        self.host = matches[0].ip
        self.mac = normalize_mac(matches[0].mac)
        return self.host

    async def _exchange(self, params: dict[str, int | bool]) -> LightState:
        try:
            async with asyncio.timeout(9):
                key = self.settings.signing_key()
                host = await self._find_host()
                light = wizlight(host, signing_key=key)
                try:
                    before = await self._read_state(light)
                    if not params:
                        return before
                    if "state" not in params and not before.on:
                        raise LightError(
                            "The light is off. Select Refresh to read its current state."
                        )
                    method = "setPilot" if "state" in params else "setState"
                    response = await light.send({"method": method, "params": params})
                    result = response.get("result")
                    if (
                        not isinstance(result, dict)
                        or result.get("success") is not True
                    ):
                        raise LightError(
                            "The bulb rejected the change. Check the WiZ signing key."
                        )
                    after = await self._read_state(light)
                    if "state" in params and after.on != params["state"]:
                        raise LightError(
                            "The bulb did not confirm the power change. Select Refresh."
                        )
                    return after
                finally:
                    await light.async_close()
        except WizLightMethodNotFound as error:
            raise LightError(
                "This bulb does not support the requested command."
            ) from error
        except (TimeoutError, OSError, WizLightError) as error:
            # pywizlight 0.6.7 includes the bulb's error code in the exception text.
            if isinstance(error, WizLightConnectionError) and any(
                code in str(error) for code in ("-32602", "-32605")
            ):
                raise LightError(
                    "The bulb rejected the command. Check the WiZ signing key."
                ) from error
            self.host = self.settings.host
            raise LightError(
                "No response from the bulb. Check its power and Wi-Fi, then select Refresh."
            ) from error

    async def _read_state(self, light: wizlight) -> LightState:
        response = await light.send({"method": "getPilot", "params": {}})
        result = response.get("result")
        if not isinstance(result, dict):
            raise LightError("The bulb did not report its state. Select Refresh.")
        mac = result.get("mac")
        if not isinstance(mac, str) or not isinstance(result.get("state"), bool):
            raise LightError("The bulb did not report its state. Select Refresh.")
        mac = normalize_mac(mac)
        if self.mac is not None and self.mac != mac:
            raise LightError(
                "This address belongs to a different bulb. Check config.toml or Refresh."
            )
        self.mac = mac

        red, green, blue = (result.get(channel) for channel in ("r", "g", "b"))
        rgb = (
            (red, green, blue)
            if all(
                type(value) is int and 0 <= value <= 255 for value in (red, green, blue)
            )
            else None
        )
        return LightState(
            on=result["state"],
            brightness=result.get("dimming"),
            rgb=rgb,
            temperature=result.get("temp"),
            scene=result.get("sceneId") or 0,
        )
