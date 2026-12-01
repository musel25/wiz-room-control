"""Launch the app or install its desktop entry."""

import argparse
import os
import sys
from pathlib import Path


def desktop_value(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def install_launcher() -> Path:
    applications = (
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        / "applications"
    )
    applications.mkdir(parents=True, exist_ok=True)
    entry = applications / "io.github.musel25.WizRoomControl.desktop"
    project = Path(__file__).resolve().parents[1]
    executable = sys.executable.replace("%", "%%")
    for character in '\\"$`':
        executable = executable.replace(character, "\\" + character)
    command = desktop_value(f'"{executable}" -m wiz_room_control')
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=WiZ Room Control\n"
        "Comment=Control a WiZ room light\n"
        f"Exec={command}\n"
        f"Path={desktop_value(str(project))}\n"
        "Icon=preferences-desktop-color\n"
        "Terminal=false\n"
        "Categories=Utility;\n",
        encoding="utf-8",
    )
    return entry


def main():
    parser = argparse.ArgumentParser(description="Control a WiZ room light.")
    parser.add_argument(
        "--install-launcher",
        action="store_true",
        help="add the app to your desktop menu",
    )
    args = parser.parse_args()
    if args.install_launcher:
        print(install_launcher())
        return

    import tkinter as tk

    from .window import RoomWindow

    root = tk.Tk(className="WiZRoomControl")
    RoomWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
