import tkinter as tk
from tkinter import ttk

def on_close():
    root.destroy()

root = tk.Tk()
root.protocol("WM_DELETE_WINDOW", on_close)
ttk.Label(root, text="Input").grid(row=0, column=0)
ttk.Entry(root, textvariable=tk.StringVar()).grid(row=0, column=1)
ttk.Label(root, text="Output").grid(row=0, column=2)
ttk.Entry(root, textvariable=tk.StringVar()).grid(row=0, column=3)
ttk.Label(root, text="Mode").grid(column=0, row=1)
mode=ttk.Combobox(master=root, values=["scr","shc","shr","mlt","mc","nxi","sl2","slr","rad"])
mode.current(0)
mode.grid(column=1, row=1)
ttk.Label(root, text="Dither").grid(column=2, row=1)
dither=ttk.Combobox(master=root,
                    values=[
                        "Bayer", "Floyd Steinberg", "Atkinson", "None", "Halftone4",
                        "Blue Noise", "Noise", "Jarvis", "Stucki", "Burkes", "Sierra",
                        "Sierra2", "Sierra Lite", "Riemersma"
                    ])
dither.current(0)
dither.grid(column=3, row=1)

root.mainloop()


