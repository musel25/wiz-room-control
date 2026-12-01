"""Tk desktop window for the room light."""

import asyncio
import logging
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import colorchooser, ttk
from tkinter.font import nametofont

from .bulb import Bulb, LightError, LightState, Settings

BACKGROUND = "#191715"
PANEL = "#25211d"
CONTROL = "#352e27"
CONTROL_HOVER = "#473b30"
TEXT = "#fbf3e9"
MUTED = "#c2b4a4"
ACCENT = "#ffca91"
ACCENT_HOVER = "#ffdebb"
ERROR = "#ffbaaa"
PRESETS = (
    ("Warm white", {"temp": 2700}, "#ffc384"),
    ("Daylight", {"temp": 5000}, "#e1eeff"),
    ("Red", {"r": 255, "g": 0, "b": 0, "w": 0, "c": 0}, "#ff8a80"),
    ("Blue", {"r": 0, "g": 100, "b": 255, "w": 0, "c": 0}, "#92b6ff"),
)


class RoomWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.bulb: Bulb | None = None
        self.state: LightState | None = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wiz")
        self.pending = None
        self.brightness_timer = None
        self.brightness = tk.IntVar(value=10)
        self.section_controls = []
        self.preset_buttons = []

        root.title("WiZ Room Control")
        root.configure(background=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-r>", lambda _event: self.refresh())
        root.bind_class("TButton", "<Return>", lambda event: event.widget.invoke())
        self.font = nametofont("TkDefaultFont").actual("family")
        self.configure_styles()
        self.build()
        self.render()
        root.update_idletasks()
        root.minsize(max(434, root.winfo_reqwidth()), max(540, root.winfo_reqheight()))
        self.refresh()

    def configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Room.TButton",
            font=(self.font, 10, "bold"),
            padding=(14, 9),
            background=CONTROL,
            foreground=TEXT,
            bordercolor=CONTROL,
            lightcolor=CONTROL,
            darkcolor=CONTROL,
            focuscolor=ACCENT,
            relief="flat",
        )
        style.map(
            "Room.TButton",
            background=[
                ("disabled", PANEL),
                ("pressed", CONTROL_HOVER),
                ("active", CONTROL_HOVER),
            ],
            foreground=[("disabled", MUTED)],
        )
        style.configure(
            "Power.Room.TButton",
            background=ACCENT,
            foreground=BACKGROUND,
            bordercolor=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            focuscolor=BACKGROUND,
        )
        style.map(
            "Power.Room.TButton",
            background=[("disabled", CONTROL), ("active", ACCENT_HOVER)],
        )
        style.configure("Selected.Room.TButton", foreground=ACCENT, bordercolor=ACCENT)

    def label(
        self, parent, text, *, size=10, color=TEXT, weight="normal", bg=BACKGROUND
    ):
        return tk.Label(
            parent,
            text=text,
            background=bg,
            foreground=color,
            font=(self.font, size, weight),
            borderwidth=0,
            anchor="w",
        )

    def build(self):
        layout = tk.Frame(self.root, background=BACKGROUND, padx=24, pady=22)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(0, weight=1)

        header = tk.Frame(layout, background=BACKGROUND)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        self.label(header, "Room light", size=21, weight="bold").pack(side="left")
        self.refresh_button = ttk.Button(
            header,
            text="Refresh",
            style="Room.TButton",
            command=self.refresh,
        )
        self.refresh_button.pack(side="right", padx=(12, 0))

        panel = tk.Frame(layout, background=PANEL, padx=16, pady=14)
        panel.grid(row=1, column=0, sticky="ew")
        panel.columnconfigure(1, weight=1)
        self.light_icon = tk.Canvas(
            panel, width=72, height=72, bg=PANEL, highlightthickness=0
        )
        self.light_icon.grid(row=0, column=0, rowspan=2, padx=(0, 14))
        self.power_label = self.label(panel, "", size=17, weight="bold", bg=PANEL)
        self.power_label.grid(row=0, column=1, sticky="ws")
        self.color_label = self.label(panel, "", color=MUTED, bg=PANEL)
        self.color_label.grid(row=1, column=1, sticky="wn", pady=(4, 0))
        self.power_button = ttk.Button(
            panel, style="Power.Room.TButton", command=self.toggle
        )
        self.power_button.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 0))

        brightness_header = tk.Frame(layout, background=BACKGROUND)
        brightness_header.grid(row=2, column=0, sticky="ew", pady=(22, 5))
        self.label(brightness_header, "Brightness", size=12, weight="bold").pack(
            side="left"
        )
        self.brightness_label = self.label(brightness_header, "", size=12, color=ACCENT)
        self.brightness_label.pack(side="right")
        slider = tk.Scale(
            layout,
            from_=10,
            to=100,
            variable=self.brightness,
            orient="horizontal",
            showvalue=False,
            command=self.queue_brightness,
            takefocus=True,
            borderwidth=0,
            highlightthickness=2,
            highlightbackground=BACKGROUND,
            highlightcolor=ACCENT,
            bg=ACCENT,
            activebackground=ACCENT_HOVER,
            troughcolor=CONTROL,
            sliderrelief="flat",
            sliderlength=24,
            width=11,
        )
        slider.grid(row=3, column=0, sticky="ew")
        self.section_controls.append(slider)
        endpoints = tk.Frame(layout, background=BACKGROUND)
        endpoints.grid(row=4, column=0, sticky="ew", pady=(3, 0))
        self.label(endpoints, "10%", color=MUTED).pack(side="left")
        self.label(endpoints, "100%", color=MUTED).pack(side="right")

        self.label(layout, "Color", size=12, weight="bold").grid(
            row=5,
            column=0,
            sticky="w",
            pady=(20, 8),
        )
        colors = tk.Frame(layout, background=BACKGROUND)
        colors.grid(row=6, column=0, sticky="ew")
        colors.columnconfigure((0, 1), weight=1, uniform="colors")
        for index, (text, params, color) in enumerate(PRESETS):
            cell = tk.Frame(colors, background=color)
            cell.grid(
                row=index // 2,
                column=index % 2,
                sticky="ew",
                padx=(0, 4) if index % 2 == 0 else (4, 0),
                pady=(0, 7),
            )
            button = ttk.Button(
                cell,
                text=text,
                style="Room.TButton",
                command=lambda params=params: self.change(**params),
            )
            button.pack(fill="x", padx=(4, 0))
            self.preset_buttons.append(button)
            self.section_controls.append(button)

        custom = ttk.Button(
            colors,
            text="Choose custom color…",
            style="Room.TButton",
            command=self.choose_color,
        )
        custom.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.section_controls.append(custom)

        self.status = self.label(layout, "", color=MUTED)
        self.status.configure(wraplength=378, justify="left")
        self.status.grid(row=7, column=0, sticky="ew", pady=(15, 0))
        self.status.bind(
            "<Configure>", lambda event: self.status.configure(wraplength=event.width)
        )

    def draw_icon(self, color):
        canvas = self.light_icon
        canvas.delete("all")
        canvas.create_oval(4, 4, 68, 68, fill=BACKGROUND, outline=CONTROL, width=2)
        canvas.create_line(
            30,
            47,
            30,
            43,
            24,
            34,
            24,
            26,
            29,
            20,
            36,
            18,
            43,
            20,
            48,
            26,
            48,
            34,
            42,
            43,
            42,
            47,
            30,
            47,
            fill=color,
            width=2,
            smooth=True,
            splinesteps=20,
        )
        canvas.create_line(31, 51, 41, 51, fill=color, width=2, capstyle="round")
        canvas.create_line(34, 55, 38, 55, fill=color, width=2, capstyle="round")

    def render(self):
        state = self.state
        usable = state is not None and self.pending is None
        adjustable = usable and state.on
        self.refresh_button.configure(state="disabled" if self.pending else "normal")
        self.power_button.configure(
            text="Turn off" if state and state.on else "Turn on",
            state="normal" if usable else "disabled",
        )
        for control in self.section_controls:
            control.configure(state="normal" if adjustable else "disabled")

        if state is None:
            self.power_label.configure(text="Unknown")
        else:
            self.power_label.configure(text="On" if state.on else "Off")
        self.brightness.set(state.brightness or 10 if state else 10)
        shown_brightness = adjustable and state.brightness is not None
        self.brightness_label.configure(
            text=f"{state.brightness}%" if shown_brightness else "—"
        )

        description = "WiZ bulb"
        icon_color = MUTED
        selected = None
        if state and state.on:
            icon_color = ACCENT
            if state.scene:
                description = "Scene active"
            elif state.temperature:
                description = f"{state.temperature} K"
                selected = next(
                    (
                        i
                        for i, (_, params, _) in enumerate(PRESETS)
                        if params.get("temp") == state.temperature
                    ),
                    None,
                )
            elif state.rgb:
                description = rgb_hex(state.rgb)
                icon_color = description
                selected = next(
                    (
                        i
                        for i, (_, params, _) in enumerate(PRESETS)
                        if tuple(params.get(c) for c in ("r", "g", "b")) == state.rgb
                    ),
                    None,
                )
            if selected is not None:
                description, _, icon_color = PRESETS[selected]
        self.color_label.configure(text=description)
        self.draw_icon(icon_color)
        for index, button in enumerate(self.preset_buttons):
            button.configure(
                style="Selected.Room.TButton" if index == selected else "Room.TButton"
            )

    def refresh(self):
        if self.pending:
            return
        if self.bulb is None:
            try:
                self.bulb = Bulb(Settings.load())
            except LightError as error:
                self.status.configure(text=str(error), foreground=ERROR)
                return
        self.submit(lambda: self.bulb.read(rediscover=True), "Reading the light…")

    def toggle(self):
        if self.state is not None:
            self.change(state=not self.state.on)

    def choose_color(self):
        current = self.state and self.state.rgb
        color = colorchooser.askcolor(
            color=rgb_hex(current) if current else "#ffca91",
            title="Light color",
            parent=self.root,
        )[1]
        if color:
            channels = bytes.fromhex(color.removeprefix("#"))
            self.change(r=channels[0], g=channels[1], b=channels[2], w=0, c=0)

    def queue_brightness(self, value):
        if self.pending or not self.state or not self.state.on:
            return
        brightness = int(float(value))
        self.brightness_label.configure(text=f"{brightness}%")
        self.cancel_brightness()
        if brightness != self.state.brightness:
            self.brightness_timer = self.root.after(
                300, lambda: self.change(dimming=brightness)
            )

    def cancel_brightness(self):
        if self.brightness_timer is not None:
            self.root.after_cancel(self.brightness_timer)
            self.brightness_timer = None

    def change(self, **params):
        self.submit(lambda: self.bulb.change(**params), "Applying change…")

    def submit(self, operation, message):
        if self.pending:
            return
        self.cancel_brightness()
        self.pending = self.pool.submit(lambda: asyncio.run(operation()))
        self.refresh_button.configure(state="disabled")
        self.power_button.configure(state="disabled")
        for control in self.section_controls:
            control.configure(state="disabled")
        self.status.configure(text=message, foreground=MUTED)
        self.root.after(35, self.finish_request)

    def finish_request(self):
        if not self.pending.done():
            self.root.after(35, self.finish_request)
            return
        finished, self.pending = self.pending, None
        try:
            self.state = finished.result()
        except LightError as error:
            self.state = None
            self.status.configure(text=str(error), foreground=ERROR)
        except Exception:
            self.state = None
            logging.getLogger(__name__).exception("Cannot complete the WiZ request")
            self.status.configure(
                text="The request failed. Select Refresh to try again.",
                foreground=ERROR,
            )
        else:
            status = (
                "Connected"
                if self.state.on
                else "Turn on the light to adjust brightness and color."
            )
            self.status.configure(text=status, foreground=MUTED)
        self.render()

    def close(self):
        self.cancel_brightness()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def rgb_hex(rgb):
    return "#" + bytes(rgb).hex()
