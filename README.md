# WiZ Room Control

A Linux desktop app for controlling a WiZ room light over your local network.

- Turn the light on or off.
- Set brightness from 10% to 100%. The bulb changes brightness when you release the slider.
- Choose warm white, daylight, red, blue, or a custom color.
- The app reads the bulb when the window opens or returns from being hidden. Select **Refresh** or press **Ctrl+R** to read it at any time.

## Install and open

You need a Linux desktop, Python 3.11 or later with Tk, and [uv](https://docs.astral.sh/uv/getting-started/installation/). On Debian or Ubuntu, install the `python3-tk` package if Tk is missing.

```sh
git clone --branch v0.1.1 https://github.com/musel25/wiz-room-control.git
cd wiz-room-control
uv sync --locked --python /usr/bin/python3
uv run --locked python -m wiz_room_control --install-launcher
```

If `/usr/bin/python3` is older than 3.11 or lacks Tk, use the path to your Python installation with Tk.

Open **WiZ Room Control** from your desktop app menu. You can also run it from the repository directory.

```sh
uv run --locked python -m wiz_room_control
```

Keep the repository directory in place for the launcher to work. Run the install command again if you move the directory or change the Python environment.

## Connect your bulb

Connect your computer to the bulb's local network. Enable local control in the WiZ app if your bulb requires it. WiZ Room Control discovers a single bulb at startup.

Create `~/.config/wiz-room-control/config.toml` if discovery finds several bulbs or needs the broadcast address of your Wi-Fi network. Set the bulb's MAC address for discovery or set a fixed IPv4 address. If you set both, the app checks that the address belongs to the specified bulb.

```toml
# Example values. Replace them with your bulb and network settings.
mac = "AA:BB:CC:DD:EE:FF"
broadcast = "192.0.2.255"
# host = "192.0.2.10"
# signing_key_file = "~/.config/wiz-room/signing-key"
```

If your bulb requires signed requests, save the key from your WiZ local integration export as a text file. The file must contain only the 32 hexadecimal characters of the key. The app uses `~/.config/wiz-room/signing-key` by default if that file exists. To use a different file, set `signing_key_file`. Config and key files stay on your computer.

## Run the checks

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
uv run --locked python -m compileall -q wiz_room_control
```
