"""Tk desktop window for the room light."""

import asyncio
import logging
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import colorchooser, ttk
from tkinter.font import nametofont

from . import LOGO_PATH
from .bulb import Bulb, LightError, LightState, Settings

BACKGROUND = "#f7f7fc"
PANEL = "#211d37"
PANEL_TEXT = "#fdfbff"
PANEL_MUTED = "#c8c0dd"
CONTROL = "#ffffff"
BORDER = "#dedbea"
CONTROL_HOVER = "#eeebfb"
TEXT = "#242135"
MUTED = "#605b74"
ACCENT = "#5540a0"
ACCENT_HOVER = "#674fba"
ERROR = "#9c2737"
PRESETS = (
    ("Warm white", {"temp": 2700}, "#ffc384"),
    ("Daylight", {"temp": 5000}, "#c5dafe"),
    ("Red", {"r": 255, "g": 0, "b": 0, "w": 0, "c": 0}, "#fa7b89"),
    ("Blue", {"r": 0, "g": 100, "b": 255, "w": 0, "c": 0}, "#8aaaff"),
)


class RoomWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.bulb: Bulb | None = None
        self.state: LightState | None = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wiz")
        self.pending = None
        self.brightness_timer = None
        self.dragging_brightness = False
        self.brightness = tk.DoubleVar(value=10)
        self.section_controls = []
        self.preset_buttons = []
        self.images = []

        root.title("WiZ Room Control")
        root.configure(background=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-r>", lambda _event: self.refresh())
        root.bind_class("TButton", "<Return>", lambda event: event.widget.invoke())
        self.logo = tk.PhotoImage(master=root, file=LOGO_PATH)
        self.header_logo = self.logo.subsample(6)
        root.iconphoto(True, self.logo, self.header_logo)
        self.font = nametofont("TkDefaultFont").actual("family")
        self.configure_styles()
        self.build()
        self.render()
        root.bind("<Map>", self.refresh_on_open)
        root.update_idletasks()
        root.minsize(max(482, root.winfo_reqwidth()), root.winfo_reqheight())

    def configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        self.create_surfaces(style)
        style.configure(
            "Room.TButton",
            font=(self.font, 9, "bold"),
            padding=(12, 7),
            width=0,
            foreground=TEXT,
        )
        style.map("Room.TButton", foreground=[("disabled", MUTED)])
        style.configure(
            "Power.Room.TButton",
            font=(self.font, 10, "bold"),
            padding=(15, 9),
            foreground="#30234f",
        )
        style.map("Power.Room.TButton", foreground=[("disabled", PANEL_MUTED)])
        style.configure(
            "Preset.Room.TButton", padding=(7, 8), font=(self.font, 8, "bold")
        )
        style.map(
            "Preset.Room.TButton",
            foreground=[("disabled", MUTED), ("selected", ACCENT)],
        )
        style.configure("Room.Horizontal.TScale", background=BACKGROUND)

    def create_surfaces(self, style):
        def button_surface(name, backdrop, fill, border, variants):
            states = [
                (state, self.rounded_surface(25, 25, 10, color, backdrop, stroke))
                for state, color, stroke in variants
            ]
            style.element_create(
                name,
                "image",
                self.rounded_surface(25, 25, 10, fill, backdrop, border),
                *states,
                border=11,
                sticky="nsew",
            )
            return [
                (
                    name,
                    {
                        "sticky": "nsew",
                        "children": [
                            (
                                "Button.padding",
                                {
                                    "sticky": "nsew",
                                    "children": [
                                        ("Button.label", {"sticky": "nsew"}),
                                    ],
                                },
                            ),
                        ],
                    },
                )
            ]

        style.layout(
            "Room.TButton",
            button_surface(
                "Room.button",
                BACKGROUND,
                CONTROL,
                BORDER,
                [
                    ("disabled", BACKGROUND, BORDER),
                    ("focus", "#f2eefe", ACCENT),
                    ("pressed", "#e2dbfa", ACCENT),
                    ("selected", "#eeebfb", ACCENT),
                    ("active", CONTROL_HOVER, "#c5badc"),
                ],
            ),
        )
        style.layout(
            "Power.Room.TButton",
            button_surface(
                "Room.power",
                PANEL,
                "#eeebff",
                None,
                [
                    ("disabled", "#38314d", None),
                    ("focus", "#eeebff", "#9d81f0"),
                    ("pressed", "#cbb9fb", None),
                    ("active", "#dfd4fd", None),
                ],
            ),
        )
        style.element_create(
            "Room.panel",
            "image",
            self.rounded_surface(37, 37, 16, PANEL, BACKGROUND),
            border=17,
            sticky="nsew",
        )
        style.layout("Room.TFrame", [("Room.panel", {"sticky": "nsew"})])
        style.element_create(
            "Room.Scale.trough",
            "image",
            self.rounded_surface(13, 10, 5, "#dfd7f3", BACKGROUND),
            ("disabled", self.rounded_surface(13, 10, 5, "#e8e6ef", BACKGROUND)),
            ("focus", self.rounded_surface(13, 10, 5, "#d6c8f7", BACKGROUND, ACCENT)),
            border=(6, 0),
            sticky="ew",
        )
        style.element_create(
            "Room.Scale.slider",
            "image",
            self.rounded_surface(23, 23, 11, ACCENT),
            ("disabled", self.rounded_surface(23, 23, 11, "#a59bbf")),
            ("active", self.rounded_surface(23, 23, 11, ACCENT_HOVER)),
        )
        style.layout(
            "Room.Horizontal.TScale",
            [
                (
                    "Room.Scale.trough",
                    {
                        "sticky": "ew",
                        "children": [
                            ("Room.Scale.slider", {"side": "left", "sticky": ""}),
                        ],
                    },
                ),
            ],
        )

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
        layout = tk.Frame(self.root, background=BACKGROUND, padx=26, pady=22)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(0, weight=1)

        header = tk.Frame(layout, background=BACKGROUND)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 17))
        tk.Label(
            header, image=self.header_logo, background=BACKGROUND, borderwidth=0
        ).pack(side="left", padx=(0, 9))
        self.label(header, "Room light", size=17, weight="bold").pack(side="left")
        self.refresh_button = ttk.Button(
            header,
            text="Refresh",
            style="Room.TButton",
            command=self.refresh,
        )
        self.refresh_button.pack(side="right", padx=(12, 0))

        panel = ttk.Frame(layout, style="Room.TFrame", padding=(14, 12))
        panel.grid(row=1, column=0, sticky="ew")
        panel.columnconfigure(1, weight=1)
        self.light_icon = tk.Canvas(
            panel, width=94, height=94, bg=PANEL, highlightthickness=0
        )
        self.light_icon.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        self.power_label = self.label(
            panel, "", size=17, color=PANEL_TEXT, weight="bold", bg=PANEL
        )
        self.power_label.grid(row=0, column=1, sticky="ws")
        self.color_label = self.label(panel, "", size=9, color=PANEL_MUTED, bg=PANEL)
        self.color_label.grid(row=1, column=1, sticky="wn", pady=(3, 0))
        self.power_button = ttk.Button(
            panel, style="Power.Room.TButton", command=self.toggle
        )
        self.power_button.grid(row=0, column=2, rowspan=2, sticky="e", padx=(12, 4))

        brightness_header = tk.Frame(layout, background=BACKGROUND)
        brightness_header.grid(row=2, column=0, sticky="ew", pady=(22, 6))
        self.label(brightness_header, "Brightness", size=11, weight="bold").pack(
            side="left"
        )
        self.brightness_label = self.label(
            brightness_header, "", size=11, color=ACCENT, weight="bold"
        )
        self.brightness_label.pack(side="right")
        slider = ttk.Scale(
            layout,
            from_=10,
            to=100,
            variable=self.brightness,
            orient="horizontal",
            command=self.queue_brightness,
            takefocus=True,
            style="Room.Horizontal.TScale",
        )
        slider.grid(row=3, column=0, sticky="ew")
        for button in (1, 2, 3):
            slider.bind(f"<ButtonPress-{button}>", self.begin_brightness_drag)
            slider.bind(f"<B{button}-Motion>", self.move_brightness_drag)
            slider.bind(f"<ButtonRelease-{button}>", self.end_brightness_drag)
        self.section_controls.append(slider)

        color_header = tk.Frame(layout, background=BACKGROUND)
        color_header.grid(row=5, column=0, sticky="ew", pady=(20, 9))
        self.label(color_header, "Color", size=11, weight="bold").pack(side="left")
        custom = ttk.Button(
            color_header,
            text="Custom color…",
            style="Room.TButton",
            command=self.choose_color,
        )
        custom.pack(side="right")
        colors = tk.Frame(layout, background=BACKGROUND)
        colors.grid(row=6, column=0, sticky="ew")
        colors.columnconfigure(tuple(range(len(PRESETS))), weight=1, uniform="colors")
        for index, (text, params, color) in enumerate(PRESETS):
            dot = self.rounded_surface(23, 23, 11, color)
            button = ttk.Button(
                colors,
                text=text,
                image=dot,
                compound="top",
                style="Preset.Room.TButton",
                command=lambda params=params: self.change(**params),
            )
            gap = 0 if index == len(PRESETS) - 1 else 8
            button.grid(row=0, column=index, sticky="ew", padx=(0, gap))
            self.preset_buttons.append(button)
            self.section_controls.append(button)
        self.section_controls.append(custom)

        tk.Frame(layout, height=1, background=BORDER).grid(
            row=7, column=0, sticky="ew", pady=(18, 10)
        )
        self.status = self.label(layout, "", size=8, color=MUTED)
        self.status.configure(wraplength=425, justify="left")
        self.status.grid(row=8, column=0, sticky="ew")
        self.status.bind(
            "<Configure>", lambda event: self.status.configure(wraplength=event.width)
        )

    def rounded_surface(self, width, height, radius, color, backdrop=None, border=None):
        image = tk.PhotoImage(master=self.root, width=width, height=height)
        self.images.append(image)
        for y in range(height):
            for x in range(width):
                dx = max(radius - x - 0.5, x + 0.5 - (width - radius), 0)
                dy = max(radius - y - 0.5, y + 0.5 - (height - radius), 0)
                distance = radius - (dx**2 + dy**2) ** 0.5
                if distance < 0.5:
                    if backdrop:
                        image.put(backdrop, (x, y))
                else:
                    image.put(border if border and distance < 1.5 else color, (x, y))
        return image

    def draw_icon(self, color):
        canvas = self.light_icon
        canvas.delete("all")
        size, center = 94, 47
        self.glow = tk.PhotoImage(master=canvas, width=size, height=size)
        background = bytes.fromhex(PANEL[1:])
        tint = bytes.fromhex(color[1:])
        rows = []
        for y in range(size):
            pixels = []
            for x in range(size):
                distance = ((x - center) ** 2 + (y - center) ** 2) ** 0.5
                strength = max(0, 1 - distance / center) ** 1.7 * 0.7
                pixels.append(
                    rgb_hex(
                        round(base + (target - base) * strength)
                        for base, target in zip(background, tint)
                    )
                )
            rows.append("{" + " ".join(pixels) + "}")
        self.glow.put(" ".join(rows))
        canvas.create_image(0, 0, anchor="nw", image=self.glow)
        canvas.create_line(
            41,
            56,
            41,
            52,
            35,
            44,
            35,
            37,
            40,
            31,
            47,
            29,
            54,
            31,
            59,
            37,
            59,
            44,
            53,
            52,
            53,
            56,
            41,
            56,
            fill=PANEL_TEXT,
            width=2,
            smooth=True,
            splinesteps=16,
        )
        canvas.create_line(42, 61, 52, 61, fill=PANEL_TEXT, width=2, capstyle="round")
        canvas.create_line(45, 65, 49, 65, fill=PANEL_TEXT, width=2, capstyle="round")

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
            control.state(["!disabled"] if adjustable else ["disabled"])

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
        icon_color = "#453b63"
        selected = None
        if state and state.on:
            icon_color = "#f2dec3"
            if state.scene:
                description = "Scene active"
            elif state.temperature:
                description = f"White · {state.temperature} K"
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
            button.state(["selected"] if index == selected else ["!selected"])

    def refresh_on_open(self, event):
        if event.widget is self.root:
            self.dragging_brightness = False
            self.refresh()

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

    def begin_brightness_drag(self, event):
        slider = event.widget
        if not slider.instate(["disabled"]):
            self.cancel_brightness()
            self.dragging_brightness = True
            slider.focus_set()
            if not slider.identify(event.x, event.y).endswith("slider"):
                slider.set(slider.get(event.x, event.y))
        return "break"

    def move_brightness_drag(self, event):
        if self.dragging_brightness:
            slider = event.widget
            slider.set(slider.get(event.x, event.y))
        return "break"

    def end_brightness_drag(self, _event):
        if self.dragging_brightness:
            self.dragging_brightness = False
            self.apply_brightness()
        return "break"

    def queue_brightness(self, value):
        if self.pending or not self.state or not self.state.on:
            return
        brightness = round(float(value))
        self.brightness_label.configure(text=f"{brightness}%")
        self.cancel_brightness()
        if not self.dragging_brightness and brightness != self.state.brightness:
            self.brightness_timer = self.root.after(300, self.apply_brightness)

    def apply_brightness(self):
        self.cancel_brightness()
        brightness = round(self.brightness.get())
        if self.state and self.state.on and brightness != self.state.brightness:
            self.change(dimming=brightness)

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
        self.dragging_brightness = False
        self.pending = self.pool.submit(lambda: asyncio.run(operation()))
        self.refresh_button.configure(state="disabled")
        self.power_button.configure(state="disabled")
        for control in self.section_controls:
            control.state(["disabled"])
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
