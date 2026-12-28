"""Host filter dialog: which hosts TLauncher and the game may reach."""

import tkinter as tk
from functools import partial
from tkinter import messagebox, ttk

from core.config import load_config, save_config
from core.hosts import ALLOW_PRESETS, BLOCK_PRESETS, normalize_host, normalize_hosts
from ui.base import GUIBase


class HostList(ttk.LabelFrame):
    """Scrollable checkbox list of hosts with a box to add more."""

    def __init__(self, parent, title, saved, presets, bg):
        super().__init__(parent, text=title, padding=10)
        self._notes = dict(presets)
        self._vars: dict[str, tk.BooleanVar] = {}

        toggles = ttk.Frame(self)
        toggles.pack(fill=tk.X, pady=(0, 8))
        for text, state in (("Check all", True), ("Uncheck all", False)):
            ttk.Button(toggles, text=text, command=partial(self.set_all, state)).pack(
                side=tk.LEFT, padx=(0, 8)
            )

        area = ttk.Frame(self)
        area.pack(fill=tk.BOTH, expand=True)
        self._canvas = tk.Canvas(area, width=400, height=300, bg=bg, highlightthickness=0)
        bar = ttk.Scrollbar(area, orient=tk.VERTICAL, command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=bar.set)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        self._rows = ttk.Frame(self._canvas)
        self._canvas.create_window((0, 0), window=self._rows, anchor=tk.NW)
        self._rows.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._bind_wheel(self._canvas)

        add = ttk.Frame(self)
        add.pack(fill=tk.X, pady=(10, 0))
        self.entry = ttk.Entry(add)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind("<Return>", lambda _e: self.add_typed())
        ttk.Button(add, text="Add", width=6, command=self.add_typed).pack(side=tk.LEFT, padx=(8, 0))

        for host, enabled in normalize_hosts(saved, presets).items():
            self._add_row(host, enabled)

    def _bind_wheel(self, widget):
        widget.bind("<Button-4>", lambda _e: self._canvas.yview_scroll(-2, "units"))
        widget.bind("<Button-5>", lambda _e: self._canvas.yview_scroll(2, "units"))

    def _add_row(self, host, enabled):
        var = self._vars[host] = tk.BooleanVar(value=enabled)
        row = ttk.Frame(self._rows)
        row.pack(fill=tk.X, anchor=tk.W)
        check = ttk.Checkbutton(row, text=host, variable=var)
        check.pack(side=tk.LEFT)
        note = self._notes.get(host)
        widgets = [row, check]
        if note:
            label = ttk.Label(row, text=note, foreground="gray", font=("Segoe UI", 8))
            label.pack(side=tk.LEFT, padx=(8, 0))
            widgets.append(label)
        else:

            def remove():
                del self._vars[host]
                row.destroy()

            ttk.Button(row, text="Remove", padding=2, command=remove).pack(
                side=tk.LEFT, padx=(8, 0)
            )
        for widget in widgets:
            self._bind_wheel(widget)

    def add_typed(self) -> bool:
        """Add what's in the entry box; False if it isn't a usable hostname."""
        text = self.entry.get().strip()
        if not text:
            return True
        host = normalize_host(text)
        if not host:
            messagebox.showerror(
                "Not a hostname",
                f"'{text}' is not a hostname. Use something like example.com "
                "(IP addresses can't be filtered).",
                parent=self,
            )
            return False
        if host in self._vars:
            self._vars[host].set(True)
        else:
            self._add_row(host, True)
        self.entry.delete(0, tk.END)
        self._canvas.update_idletasks()
        self._canvas.yview_moveto(1.0)
        return True

    def set_all(self, enabled: bool):
        for var in self._vars.values():
            var.set(enabled)

    def values(self) -> dict[str, bool]:
        return {host: bool(var.get()) for host, var in self._vars.items()}


class HostsMixin(GUIBase):
    """The host filter dialog, opened from Settings."""

    def open_hosts_dialog(self, parent: tk.Misc) -> None:
        win = tk.Toplevel(self.window)
        win.title("Host filter")
        win.transient(self.window)
        win.configure(bg=self.colors["bg"])

        frame = ttk.Frame(win, padding=20)
        frame.pack(fill=tk.BOTH, expand=True)

        mode = tk.StringVar(value=self.config.get("host_filter", "off"))
        for value, text in (
            ("off", "Off: TLauncher and the game can reach any host"),
            ("block", "Block: refuse the ticked hosts on the left"),
            ("allow", "Allow only: refuse everything except the ticked hosts on the right"),
        ):
            ttk.Radiobutton(frame, text=text, variable=mode, value=value).pack(anchor=tk.W)

        lists = ttk.Frame(frame)
        lists.pack(fill=tk.BOTH, expand=True, pady=(12, 0))
        bg = self.colors["bg"]
        blocked = HostList(
            lists, "Blocked hosts", self.config.get("blocked_hosts"), BLOCK_PRESETS, bg
        )
        blocked.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 12))
        allowed = HostList(
            lists, "Allowed hosts", self.config.get("allowed_hosts"), ALLOW_PRESETS, bg
        )
        allowed.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text="Subdomains are included, and blocked hosts are refused in both modes. With Allow "
            "only, add your Minecraft server too. Refused hosts show up in the console.\n"
            "Applies the next time TLauncher starts; the first time, click Rebuild Image before. "
            "It filters names, so software that connects straight to an IP address gets through.",
            foreground="gray",
            font=("Segoe UI", 9),
            wraplength=860,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(12, 0))

        def save():
            if not (blocked.add_typed() and allowed.add_typed()):
                return
            values = {
                "host_filter": mode.get(),
                "blocked_hosts": blocked.values(),
                "allowed_hosts": allowed.values(),
            }
            if not save_config({**load_config(), **values}):
                messagebox.showerror("Save Failed", "Could not save the host filter.", parent=win)
                return
            self.config.update(values)
            self.log(f"\n✓ Host filter: {mode.get()} (applies the next time TLauncher starts)")
            win.destroy()

        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X, pady=(16, 0))
        ttk.Button(btns, text="Save", command=save, width=10).pack(side=tk.RIGHT)
        ttk.Button(btns, text="Cancel", command=win.destroy, width=10).pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        win.bind("<Escape>", lambda _e: win.destroy())

        win.update_idletasks()
        x = self.window.winfo_rootx() + (self.window.winfo_width() - win.winfo_width()) // 2
        y = self.window.winfo_rooty() + (self.window.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")

        def give_back_grab(event):
            if event.widget is win and parent.winfo_exists():
                parent.grab_set()

        win.bind("<Destroy>", give_back_grab)
        try:
            win.grab_set()
        except tk.TclError:
            pass  # not viewable yet on some WMs; still usable, just not modal
        win.focus_force()
