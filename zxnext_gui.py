"""Tkinter GUI front end for zxnext_convert.py built around a 640x512 viewport."""

import argparse
import io
import queue
import threading
import tkinter as tk
from contextlib import redirect_stdout
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk

import zxnext_convert
from zxnext_convert import (
    DEFAULT_TS2068_BRIGHT_BLACK,
    MODE_EXTENSIONS,
    convert_with_options,
)
from zxnext_gfx import PLACEMENTS, RESAMPLING_MODES, SCALING_MODES

VIEWPORT_W = 640
VIEWPORT_H = 512
INNER_4_3_BOX = (64, 64, 512, 384)  # (x, y, w, h) centered inside 640x512

DITHER_CHOICES = (
    "bayer",
    "floyd-steinberg",
    "atkinson",
    "none",
    "bayer2",
    "bayer4",
    "bayer8",
    "bayer16",
    "halftone4",
    "bluenoise",
    "noise",
    "jarvis",
    "stucki",
    "burkes",
    "sierra",
    "sierra2",
    "sierra-lite",
    "riemersma",
)

MODE_CHOICES = ("scr", "shc", "shr", "mlt", "mc", "nxi", "sl2", "slr", "rad")
SL2_RES_CHOICES = ("256x192", "320x256", "640x256")
SIMPLE_PAL_METHOD_CHOICES = ("legacy", "auto", "cube", "kmeans")
BANK_PAL_METHOD_CHOICES = ("legacy", "auto", "pair", "pixel", "independent", "paper")
DITHER_ENGINE_CHOICES = ("auto", "legacy", "new")


def render_to_viewport(
    image: Image.Image,
    mode: str,
    sl2_res: str,
    scale: int = 1,
    bg_color: str = "#141414",
) -> Image.Image:
    """Place a preview image onto a 640x512 screen viewport, then apply integer scale."""
    scale = max(1, int(scale))
    viewport = Image.new("RGB", (VIEWPORT_W, VIEWPORT_H), bg_color)

    if mode == "sl2" and sl2_res in ("320x256", "640x256"):
        box_x, box_y, box_w, box_h = 0, 0, VIEWPORT_W, VIEWPORT_H
    else:
        box_x, box_y, box_w, box_h = INNER_4_3_BOX

    fitted = image.resize((box_w, box_h), resample=Image.Resampling.NEAREST)
    viewport.paste(fitted, (box_x, box_y))

    if scale == 1:
        return viewport
    return viewport.resize(
        (VIEWPORT_W * scale, VIEWPORT_H * scale),
        resample=Image.Resampling.NEAREST,
    )


class ZXNextGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ZX Spectrum / Next Screen Converter")
        self.resizable(True, True)

        self.log_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._io_lock = threading.Lock()
        self.input_files: list[Path] = []
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._preview_image: Image.Image | None = None
        self._preview_meta: tuple[str, str] = ("scr", "256x192")

        self._build_vars()
        self._build_ui()
        self._update_control_states()
        self._draw_empty_viewport()

    def _build_vars(self) -> None:
        self.output_file = tk.StringVar()
        self.output_dir = tk.StringVar()
        self.mode = tk.StringVar(value="scr")
        self.sl2_res = tk.StringVar(value="256x192")
        self.scaling = tk.StringVar(value="fit-max")
        self.resample = tk.StringVar(value="bicubic")
        self.placement = tk.StringVar(value="center")
        self.fix_pixel_aspect = tk.BooleanVar(value=True)

        self.dither = tk.StringVar(value="bayer")
        self.dither_engine = tk.StringVar(value="auto")
        self.dither_gamma = tk.BooleanVar(value=False)
        self.dither_strength = tk.DoubleVar(value=1.0)
        self.error_clamp = tk.DoubleVar(value=128.0)

        self.ext_palette = tk.StringVar()
        self.palette_size = tk.StringVar(value="")
        self.pal_method = tk.StringVar(value="legacy")
        self.pal_bits = tk.IntVar(value=9)
        self.auto_pal = tk.BooleanVar(value=False)
        self.save_pal_path = tk.StringVar()

        self.ula_ext = tk.StringVar(value="none")
        self.ink_colors = tk.StringVar(value="")
        self.paper_colors = tk.StringVar(value="")
        self.hires_attr = tk.BooleanVar(value=False)
        self.nxi_pal_prefix = tk.BooleanVar(value=True)
        self.pal_append = tk.BooleanVar(value=True)

        self.ts2068_bright_black = tk.BooleanVar(value=False)
        r, g, b = DEFAULT_TS2068_BRIGHT_BLACK
        self.bb_r = tk.IntVar(value=r)
        self.bb_g = tk.IntVar(value=g)
        self.bb_b = tk.IntVar(value=b)

        self.save_image = tk.StringVar()
        self.show_preview = tk.BooleanVar(value=False)
        self.viewport_scale = tk.IntVar(value=1)
        self.show_log = tk.BooleanVar(value=False)
        self.show_options = tk.BooleanVar(value=True)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=8)
        root.pack(fill=tk.BOTH, expand=True)

        # --- Slim top bar: input + mode + status ---
        top = ttk.Frame(root)
        top.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(top, text="Add Files…", command=self._add_files).pack(side=tk.LEFT)
        self.file_summary = ttk.Label(top, text="No files selected")
        self.file_summary.pack(side=tk.LEFT, padx=(8, 14))

        ttk.Label(top, text="Mode:").pack(side=tk.LEFT)
        mode_cb = ttk.Combobox(top, textvariable=self.mode, values=MODE_CHOICES, state="readonly", width=7)
        mode_cb.pack(side=tk.LEFT, padx=(4, 6))
        mode_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_mode_change())

        self.top_sl2_cb = ttk.Combobox(
            top, textvariable=self.sl2_res, values=SL2_RES_CHOICES, state="readonly", width=8
        )
        self.top_sl2_cb.pack(side=tk.LEFT)
        self.top_sl2_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_mode_change())

        self.status_label = ttk.Label(top, text="Status: Ready")
        self.status_label.pack(side=tk.RIGHT)

        # --- Centerpiece 640x512 viewport + right control rail ---
        stage = ttk.Frame(root)
        stage.pack(fill=tk.BOTH, expand=True)

        vp_outer = ttk.Frame(stage)
        vp_outer.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.vp_canvas = tk.Canvas(
            vp_outer,
            width=VIEWPORT_W,
            height=VIEWPORT_H,
            bg="#141414",
            highlightthickness=1,
            highlightbackground="#3a3a3a",
        )
        self.vp_canvas.pack(anchor=tk.CENTER, expand=True)

        rail = ttk.Frame(stage, padding=(8, 0, 0, 0))
        rail.pack(side=tk.RIGHT, fill=tk.Y)

        self.preview_btn = ttk.Button(rail, text="Preview", command=self._start_preview, width=11)
        self.preview_btn.pack(fill=tk.X, pady=(0, 4))
        self.convert_btn = ttk.Button(rail, text="Convert", command=self._start_convert, width=11)
        self.convert_btn.pack(fill=tk.X, pady=(0, 12))

        ttk.Label(rail, text="Scale").pack(anchor="w")
        scale_cb = ttk.Combobox(
            rail, textvariable=self.viewport_scale, values=(1, 2), state="readonly", width=6
        )
        scale_cb.pack(fill=tk.X, pady=(2, 12))
        scale_cb.bind("<<ComboboxSelected>>", lambda _e: self._redraw_preview())

        ttk.Separator(rail, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 8))
        ttk.Checkbutton(rail, text="Options", variable=self.show_options, command=self._toggle_options).pack(
            anchor="w", pady=2
        )
        ttk.Checkbutton(rail, text="Log", variable=self.show_log, command=self._toggle_log).pack(
            anchor="w", pady=2
        )

        # --- Collapsible options drawer ---
        self.options_frame = ttk.Frame(root)
        self.options_frame.pack(fill=tk.X, pady=(6, 0))
        nb = ttk.Notebook(self.options_frame)
        nb.pack(fill=tk.X)

        self._build_files_io_tab(nb)
        self._build_scaling_tab(nb)
        self._build_mode_tab(nb)
        self._build_dither_tab(nb)
        self._build_palette_tab(nb)
        self._build_export_tab(nb)

        # --- Collapsible log pane ---
        self.log_frame = ttk.LabelFrame(root, text="Log", padding=4)
        self.log_text = tk.Text(self.log_frame, height=6, state=tk.DISABLED, wrap=tk.WORD)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_sb = ttk.Scrollbar(self.log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        log_sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.config(yscrollcommand=log_sb.set)

    def _build_files_io_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Files & Output")
        tab.columnconfigure(0, weight=1)

        row0 = ttk.Frame(tab)
        row0.grid(row=0, column=0, sticky="ew")
        row0.columnconfigure(0, weight=1)
        self.files_listbox = tk.Listbox(row0, height=3, selectmode=tk.EXTENDED)
        self.files_listbox.grid(row=0, column=0, sticky="ew")
        btns = ttk.Frame(row0)
        btns.grid(row=0, column=1, padx=(6, 0))
        ttk.Button(btns, text="Add…", command=self._add_files).pack(fill=tk.X)
        ttk.Button(btns, text="Remove", command=self._remove_selected).pack(fill=tk.X)
        ttk.Button(btns, text="Clear", command=self._clear_files).pack(fill=tk.X)

        row1 = ttk.Frame(tab)
        row1.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        row1.columnconfigure(1, weight=1)
        row1.columnconfigure(4, weight=1)

        ttk.Label(row1, text="File (-o):").grid(row=0, column=0, sticky="w")
        self.output_file_entry = ttk.Entry(row1, textvariable=self.output_file)
        self.output_file_entry.grid(row=0, column=1, sticky="ew", padx=4)
        self.output_file_btn = ttk.Button(row1, text="…", width=3, command=self._browse_output_file)
        self.output_file_btn.grid(row=0, column=2, padx=(0, 10))

        ttk.Label(row1, text="Dir (-D):").grid(row=0, column=3, sticky="w")
        ttk.Entry(row1, textvariable=self.output_dir).grid(row=0, column=4, sticky="ew", padx=4)
        ttk.Button(row1, text="…", width=3, command=self._browse_output_dir).grid(row=0, column=5)

    def _build_scaling_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Scaling")

        ttk.Label(tab, text="Size (--scaling):").grid(row=0, column=0, sticky="w")
        self.scaling_cb = ttk.Combobox(
            tab, textvariable=self.scaling, values=SCALING_MODES, state="readonly", width=12
        )
        self.scaling_cb.grid(row=0, column=1, sticky="w", padx=(4, 12))
        self.scaling_cb.bind("<<ComboboxSelected>>", lambda _e: self._update_control_states())

        ttk.Label(tab, text="Algorithm (--resample):").grid(row=0, column=2, sticky="w")
        self.resample_cb = ttk.Combobox(
            tab, textvariable=self.resample, values=RESAMPLING_MODES, state="readonly", width=10
        )
        self.resample_cb.grid(row=0, column=3, sticky="w", padx=(4, 12))

        ttk.Label(tab, text="Placement (--placement):").grid(row=0, column=4, sticky="w")
        self.placement_cb = ttk.Combobox(
            tab, textvariable=self.placement, values=PLACEMENTS, state="readonly", width=8
        )
        self.placement_cb.grid(row=0, column=5, sticky="w", padx=4)

        self.aspect_chk = ttk.Checkbutton(
            tab, text="Fix pixel aspect (SHR / SL2 640x256)", variable=self.fix_pixel_aspect,
            command=self._update_control_states,
        )
        self.aspect_chk.grid(row=1, column=0, columnspan=6, sticky="w", pady=(8, 0))

    def _build_mode_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Mode & ULA")

        self.nxi_prefix_chk = ttk.Checkbutton(
            tab, text="Prepend .nxi palette", variable=self.nxi_pal_prefix
        )
        self.nxi_prefix_chk.grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.pal_append_chk = ttk.Checkbutton(
            tab, text="Append .sl2/.slr/.rad palette", variable=self.pal_append
        )
        self.pal_append_chk.grid(row=0, column=1, sticky="w", padx=(0, 12))
        self.hires_attr_chk = ttk.Checkbutton(
            tab, text=".shr hires attr", variable=self.hires_attr
        )
        self.hires_attr_chk.grid(row=0, column=2, sticky="w")

        for col, (label, val) in enumerate((("No ULA ext", "none"), ("ULANext (-u)", "ulanext"), ("ULAplus (-U)", "ulaplus"))):
            ttk.Radiobutton(
                tab, text=label, variable=self.ula_ext, value=val, command=self._update_control_states
            ).grid(row=1, column=col, sticky="w", pady=(6, 0))

        ext_row = ttk.Frame(tab)
        ext_row.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(ext_row, text="Ink (-k):").pack(side=tk.LEFT)
        self.ink_entry = ttk.Entry(ext_row, textvariable=self.ink_colors, width=6)
        self.ink_entry.pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(ext_row, text="Paper (-K):").pack(side=tk.LEFT)
        self.paper_entry = ttk.Entry(ext_row, textvariable=self.paper_colors, width=6)
        self.paper_entry.pack(side=tk.LEFT, padx=4)

    def _build_dither_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Dithering")

        ttk.Label(tab, text="Algorithm (-d):").grid(row=0, column=0, sticky="w")
        ttk.Combobox(tab, textvariable=self.dither, values=DITHER_CHOICES, state="readonly", width=16).grid(
            row=0, column=1, padx=(4, 12)
        )
        ttk.Label(tab, text="Engine:").grid(row=0, column=2, sticky="w")
        ttk.Combobox(
            tab, textvariable=self.dither_engine, values=DITHER_ENGINE_CHOICES, state="readonly", width=9
        ).grid(row=0, column=3, padx=(4, 12))
        ttk.Checkbutton(tab, text="Gamma sRGB", variable=self.dither_gamma).grid(row=0, column=4, sticky="w")

        ttk.Label(tab, text="Strength:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Spinbox(tab, from_=0.0, to=4.0, increment=0.1, textvariable=self.dither_strength, width=7).grid(
            row=1, column=1, sticky="w", padx=(4, 12), pady=(6, 0)
        )
        ttk.Label(tab, text="Clamp (-c):").grid(row=1, column=2, sticky="w", pady=(6, 0))
        ttk.Spinbox(tab, from_=0.0, to=255.0, increment=1.0, textvariable=self.error_clamp, width=7).grid(
            row=1, column=3, sticky="w", padx=(4, 12), pady=(6, 0)
        )

    def _build_palette_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Palette")
        tab.columnconfigure(1, weight=1)

        ttk.Label(tab, text="External (-p):").grid(row=0, column=0, sticky="w")
        ttk.Entry(tab, textvariable=self.ext_palette).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(tab, text="…", width=3, command=self._browse_palette).grid(row=0, column=2, padx=(0, 10))

        ttk.Label(tab, text="Size (-n):").grid(row=0, column=3, sticky="w")
        ttk.Entry(tab, textvariable=self.palette_size, width=6).grid(row=0, column=4, padx=(4, 10))

        ttk.Label(tab, text="Method:").grid(row=0, column=5, sticky="w")
        self.pal_method_cb = ttk.Combobox(
            tab, textvariable=self.pal_method, values=SIMPLE_PAL_METHOD_CHOICES, state="readonly", width=11
        )
        self.pal_method_cb.grid(row=0, column=6, padx=4)

        # Replace row1 in _build_palette_tab with row1 + row2:
        row1 = ttk.Frame(tab)
        row1.grid(row=1, column=0, columnspan=7, sticky="w", pady=(6, 0))
        ttk.Radiobutton(row1, text="9-bit (-9)", variable=self.pal_bits, value=9).pack(side=tk.LEFT)
        ttk.Radiobutton(row1, text="8-bit (-8)", variable=self.pal_bits, value=8).pack(side=tk.LEFT, padx=(6, 12))
        ttk.Checkbutton(row1, text="Auto .pal", variable=self.auto_pal).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(row1, text="Save .pal (-P):").pack(side=tk.LEFT)
        ttk.Entry(row1, textvariable=self.save_pal_path, width=18).pack(side=tk.LEFT, padx=4)
        ttk.Button(row1, text="…", width=3, command=self._browse_save_pal).pack(side=tk.LEFT)

        row2 = ttk.Frame(tab)
        row2.grid(row=2, column=0, columnspan=7, sticky="w", pady=(6, 0))
        ttk.Checkbutton(
            row2, text="TS2068 bright black (-b)", variable=self.ts2068_bright_black,
            command=self._update_control_states
        ).pack(side=tk.LEFT)
        self.bb_r_spin = ttk.Spinbox(row2, from_=0, to=255, textvariable=self.bb_r, width=4)
        self.bb_r_spin.pack(side=tk.LEFT, padx=(6, 2))
        self.bb_g_spin = ttk.Spinbox(row2, from_=0, to=255, textvariable=self.bb_g, width=4)
        self.bb_g_spin.pack(side=tk.LEFT, padx=2)
        self.bb_b_spin = ttk.Spinbox(row2, from_=0, to=255, textvariable=self.bb_b, width=4)
        self.bb_b_spin.pack(side=tk.LEFT, padx=2)
        self.bb_pick_btn = ttk.Button(row2, text="Pick", command=self._pick_bright_black)
        self.bb_pick_btn.pack(side=tk.LEFT, padx=(6, 0))


    def _build_export_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb, padding=8)
        nb.add(tab, text="Export")
        tab.columnconfigure(1, weight=1)

        ttk.Label(tab, text="Save PNG (-i):").grid(row=0, column=0, sticky="w")
        ttk.Entry(tab, textvariable=self.save_image).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(tab, text="…", width=3, command=self._browse_save_image).grid(row=0, column=2, padx=(0, 12))
        ttk.Checkbutton(tab, text="Launch OS viewer on Convert (-s)", variable=self.show_preview).grid(
            row=0, column=3, sticky="w"
        )

    # --- Toggles & viewport guides ---
    def _toggle_options(self) -> None:
        if self.show_options.get():
            if self.log_frame.winfo_manager():
                self.options_frame.pack(fill=tk.X, pady=(6, 0), before=self.log_frame)
            else:
                self.options_frame.pack(fill=tk.X, pady=(6, 0))
        else:
            self.options_frame.pack_forget()

    def _toggle_log(self) -> None:
        if self.show_log.get():
            self.log_frame.pack(fill=tk.X, pady=(6, 0))
        else:
            self.log_frame.pack_forget()

    def _on_mode_change(self) -> None:
        self._update_control_states()
        if self._preview_image is None:
            self._draw_empty_viewport()


    def _draw_empty_viewport(self) -> None:
        scale = max(1, int(self.viewport_scale.get()))
        w, h = VIEWPORT_W * scale, VIEWPORT_H * scale
        self.vp_canvas.config(width=w, height=h)
        self.vp_canvas.delete("all")

        mode = self.mode.get()
        sl2_res = self.sl2_res.get()
        if mode == "sl2" and sl2_res in ("320x256", "640x256"):
            x0, y0, x1, y1 = 0, 0, w, h
            label = f"640x512 full viewport ({sl2_res})"
        else:
            bx, by, bw, bh = INNER_4_3_BOX
            x0, y0, x1, y1 = bx * scale, by * scale, (bx + bw) * scale, (by + bh) * scale
            label = "512x384 centered in 640x512"

        self.vp_canvas.create_rectangle(x0, y0, x1, y1, outline="#555555", dash=(4, 4))
        self.vp_canvas.create_text(w // 2, h // 2, text=f"{label}\nClick Preview for dry run", fill="#9a9a9a")

    def _redraw_preview(self) -> None:
        if self._preview_image is None:
            self._draw_empty_viewport()
            return
        mode, sl2_res = self._preview_meta
        scale = max(1, int(self.viewport_scale.get()))
        vp_img = render_to_viewport(self._preview_image, mode=mode, sl2_res=sl2_res, scale=scale)
        self._preview_photo = ImageTk.PhotoImage(vp_img)
        self.vp_canvas.config(width=vp_img.width, height=vp_img.height)
        self.vp_canvas.delete("all")
        self.vp_canvas.create_image(0, 0, anchor=tk.NW, image=self._preview_photo)

    # --- File dialogs & control states ---
    def _sync_file_summary(self) -> None:
        n = len(self.input_files)
        if n == 0:
            self.file_summary.config(text="No files selected")
        elif n == 1:
            self.file_summary.config(text=self.input_files[0].name)
        else:
            self.file_summary.config(text=f"{n} files")
        self._update_control_states()

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select Input Images",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"), ("All files", "*.*")],
        )
        for p in paths:
            path = Path(p)
            if path not in self.input_files:
                self.input_files.append(path)
                self.files_listbox.insert(tk.END, str(path))
        self._sync_file_summary()

    def _remove_selected(self) -> None:
        for idx in reversed(self.files_listbox.curselection()):
            self.files_listbox.delete(idx)
            del self.input_files[idx]
        self._sync_file_summary()

    def _clear_files(self) -> None:
        self.files_listbox.delete(0, tk.END)
        self.input_files.clear()
        self._sync_file_summary()

    def _browse_output_file(self) -> None:
        ext = MODE_EXTENSIONS.get(self.mode.get(), ".scr")
        path = filedialog.asksaveasfilename(defaultextension=ext, filetypes=[(f"*{ext}", f"*{ext}")])
        if path:
            self.output_file.set(path)

    def _browse_output_dir(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.output_dir.set(path)

    def _browse_palette(self) -> None:
        path = filedialog.askopenfilename()
        if path:
            self.ext_palette.set(path)

    def _browse_save_pal(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".pal", filetypes=[("*.pal", "*.pal")])
        if path:
            self.save_pal_path.set(path)

    def _browse_save_image(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("*.png", "*.png")])
        if path:
            self.save_image.set(path)

    def _pick_bright_black(self) -> None:
        rgb, _ = colorchooser.askcolor(color=(self.bb_r.get(), self.bb_g.get(), self.bb_b.get()))
        if rgb is not None:
            self.bb_r.set(int(rgb[0]))
            self.bb_g.set(int(rgb[1]))
            self.bb_b.set(int(rgb[2]))

    def _update_control_states(self) -> None:
        mode = self.mode.get()
        multi = len(self.input_files) > 1
        self.output_file_entry.config(state=tk.DISABLED if multi else tk.NORMAL)
        self.output_file_btn.config(state=tk.DISABLED if multi else tk.NORMAL)

        self.top_sl2_cb.config(state="readonly" if mode == "sl2" else tk.DISABLED)
        self.nxi_prefix_chk.config(state=tk.NORMAL if mode == "nxi" else tk.DISABLED)
        self.pal_append_chk.config(state=tk.NORMAL if mode in ("sl2", "slr", "rad") else tk.DISABLED)
        self.hires_attr_chk.config(state=tk.NORMAL if mode == "shr" else tk.DISABLED)

        scaling = self.scaling.get()
        self.resample_cb.config(state=tk.DISABLED if scaling == "none" else "readonly")
        self.placement_cb.config(state=tk.DISABLED if scaling == "full-fit" else "readonly")
        non_square = mode == "shr" or (mode == "sl2" and self.sl2_res.get() == "640x256")
        self.aspect_chk.config(
            state=tk.NORMAL if non_square and scaling != "none" else tk.DISABLED
        )

        ulanext_on = self.ula_ext.get() == "ulanext"
        self.ink_entry.config(state=tk.NORMAL if ulanext_on else tk.DISABLED)
        self.paper_entry.config(state=tk.NORMAL if ulanext_on else tk.DISABLED)
        if ulanext_on:
            methods = ("legacy",) if mode == "shr" else BANK_PAL_METHOD_CHOICES
        else:
            methods = SIMPLE_PAL_METHOD_CHOICES
        if self.pal_method.get() not in methods:
            self.pal_method.set("legacy")
        self.pal_method_cb.config(values=methods, state="readonly")

        bb_state = tk.NORMAL if self.ts2068_bright_black.get() else tk.DISABLED
        for w in (self.bb_r_spin, self.bb_g_spin, self.bb_b_spin, self.bb_pick_btn):
            w.config(state=bb_state)

    def _set_status(self, state: str) -> None:
        self.status_label.config(text=f"Status: {state}")

    def _append_log(self, text: str) -> None:
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, text)
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _selected_preview_file(self) -> Path:
        sel = self.files_listbox.curselection()
        return self.input_files[sel[0]] if sel else self.input_files[0]

    def _build_namespace(self, *, dry_run: bool) -> argparse.Namespace:
        if not self.input_files:
            raise ValueError("Please add at least one input image file.")

        pal_size_raw = self.palette_size.get().strip()
        pal_size = int(pal_size_raw) if pal_size_raw else None
        if pal_size is not None and not (2 <= pal_size <= 257):
            raise ValueError("Palette size must be between 2 and 257.")

        ink_raw = self.ink_colors.get().strip()
        paper_raw = self.paper_colors.get().strip()
        input_files = [self._selected_preview_file()] if dry_run else list(self.input_files)

        output_file = Path(self.output_file.get().strip()) if self.output_file.get().strip() else None
        if output_file is not None and len(input_files) > 1:
            output_file = None

        return argparse.Namespace(
            input_files=input_files,
            output=None if dry_run else output_file,
            output_dir=None if dry_run else (Path(self.output_dir.get().strip()) if self.output_dir.get().strip() else None),
            mode=self.mode.get(),
            scaling=self.scaling.get(),
            resample=self.resample.get(),
            placement=self.placement.get(),
            fix_pixel_aspect=self.fix_pixel_aspect.get(),
            dither=self.dither.get(),
            dither_engine=self.dither_engine.get(),
            dither_gamma=self.dither_gamma.get(),
            dither_strength=float(self.dither_strength.get()),
            error_clamp=float(self.error_clamp.get()),
            palette=Path(self.ext_palette.get().strip()) if self.ext_palette.get().strip() else None,
            palette_size=pal_size,
            pal_method=self.pal_method.get(),
            pal_bits=int(self.pal_bits.get()),
            save_pal=None if dry_run else (Path(self.save_pal_path.get().strip()) if self.save_pal_path.get().strip() else None),
            auto_pal=False if dry_run else self.auto_pal.get(),
            ts2068_bright_black=self.ts2068_bright_black.get(),
            ts_bright_black_rgb=(self.bb_r.get(), self.bb_g.get(), self.bb_b.get()),
            save_image=None if dry_run else (Path(self.save_image.get().strip()) if self.save_image.get().strip() else None),
            show=1 if dry_run else (int(self.viewport_scale.get()) if self.show_preview.get() else None),
            sl2_res=self.sl2_res.get(),
            nxi_pal_prefix=self.nxi_pal_prefix.get(),
            pal_append=self.pal_append.get(),
            hires_attr=self.hires_attr.get(),
            ulanext=self.ula_ext.get() == "ulanext",
            ulaplus=self.ula_ext.get() == "ulaplus",
            ink_colors=int(ink_raw) if ink_raw else None,
            paper_colors=int(paper_raw) if paper_raw else None,
        )

    def _start_preview(self) -> None:
        self._run_job(dry_run=True)

    def _start_convert(self) -> None:
        self._run_job(dry_run=False)

    def _run_job(self, *, dry_run: bool) -> None:
        try:
            args = self._build_namespace(dry_run=dry_run)
        except ValueError as exc:
            messagebox.showerror("Invalid Options", str(exc))
            return

        self.convert_btn.config(state=tk.DISABLED)
        self.preview_btn.config(state=tk.DISABLED)
        self._set_status("Previewing…" if dry_run else "Converting…")
        self._append_log(f"--- {'Dry-run' if dry_run else 'Convert'} {args.mode.upper()} ---\n")

        mode_snap, sl2_snap = args.mode, args.sl2_res

        def worker() -> None:
            buf = io.StringIO()
            captured: list[Image.Image] = []

            def fake_show(img_self: Image.Image, *a: object, **kw: object) -> None:
                captured.append(img_self.copy())

            with self._io_lock:
                orig_dump = zxnext_convert.save_screen_dump
                orig_pal = zxnext_convert.save_next_pal_file
                orig_img = zxnext_convert.save_preview_image
                orig_show = Image.Image.show
                try:
                    if dry_run:
                        zxnext_convert.save_screen_dump = lambda data, path, expected_min_size=0: path
                        zxnext_convert.save_next_pal_file = lambda pal, path, pal_bits=9: path
                        zxnext_convert.save_preview_image = lambda img, path: path
                        Image.Image.show = fake_show
                    with redirect_stdout(buf):
                        convert_with_options(args, fixed_mode=None)
                finally:
                    zxnext_convert.save_screen_dump = orig_dump
                    zxnext_convert.save_next_pal_file = orig_pal
                    zxnext_convert.save_preview_image = orig_img
                    Image.Image.show = orig_show

            if buf.getvalue():
                self.log_queue.put(("log", buf.getvalue()))
            if dry_run and captured:
                self.log_queue.put(("preview", (captured[-1], mode_snap, sl2_snap)))
            self.log_queue.put(("log", "Done.\n"))
            self.log_queue.put(("done", None))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._poll_queue)

    def _poll_queue(self) -> None:
        done = False
        while True:
            try:
                kind, payload = self.log_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self._append_log(str(payload))
            elif kind == "preview":
                img, mode_snap, sl2_snap = payload  # type: ignore[misc]
                self._preview_image = img
                self._preview_meta = (mode_snap, sl2_snap)
                self._redraw_preview()
            elif kind == "done":
                done = True

        if done:
            self.convert_btn.config(state=tk.NORMAL)
            self.preview_btn.config(state=tk.NORMAL)
            self._set_status("Ready")
        else:
            self.after(100, self._poll_queue)


if __name__ == "__main__":
    app = ZXNextGUI()
    app.mainloop()
