from __future__ import annotations

from typing import Callable
import customtkinter as ctk


class TopTelemetryBar(ctk.CTkFrame):
    def __init__(
        self,
        master,
        on_info: Callable[[], None],
        on_settings: Callable[[], None],
        on_reset_view: Callable[[], None],
        on_refresh: Callable[[], None],
        on_toggle_theme: Callable[[], None],
        on_updates: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            height=54,
            fg_color="#0B0F17",
            corner_radius=0,
            border_width=0,
        )
        self.pack_propagate(False)

        # Left green accent bar
        ctk.CTkFrame(self, width=4, fg_color="#16A34A", corner_radius=0).pack(
            side="left", fill="y"
        )

        # Telemetry chips
        chips_wrap = ctk.CTkFrame(self, fg_color="transparent")
        chips_wrap.pack(side="left", fill="x", expand=True, padx=(12, 8))

        self.chip_host = self._make_chip(chips_wrap, "🖥", "#38BDF8", "HOST")
        self.chip_cpu = self._make_chip(chips_wrap, "▦", "#F87171", "CPU")
        self.chip_ram = self._make_chip(chips_wrap, "▤", "#C084FC", "RAM")
        self.chip_os = self._make_chip(chips_wrap, "🌐", "#38BDF8", "OS")
        self.chip_up = self._make_chip(chips_wrap, "🕒", "#FBBF24", "UP")

        # Right action icons (No Go Premium)
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="right", padx=(6, 12))

        self.btn_update = ctk.CTkButton(
            actions,
            text="Update",
            width=70,
            height=34,
            corner_radius=6,
            fg_color="#151B26",
            hover_color="#242E42",
            border_width=1,
            border_color="#263248",
            text_color="#94A3B8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=on_updates,
        )
        self.btn_update.pack(side="left", padx=3)
        self.btn_info = self._make_icon_btn(actions, "ⓘ", "#38BDF8", on_info)
        self.btn_tools = self._make_icon_btn(actions, "🛠", "#A78BFA", on_settings)
        self.btn_reset = self._make_icon_btn(actions, "⤢", "#34D399", on_reset_view)
        self.btn_refresh = self._make_icon_btn(actions, "↻", "#22C55E", on_refresh)
        self.btn_theme = self._make_icon_btn(actions, "☀", "#FACC15", on_toggle_theme)

        ctk.CTkFrame(self, height=1, fg_color="#1E293B", corner_radius=0).place(
            relx=0, rely=1.0, anchor="sw", relwidth=1.0
        )

    def _make_chip(self, parent, icon: str, color: str, text: str) -> ctk.CTkLabel:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(side="left", padx=(0, 14))

        ctk.CTkLabel(
            frame,
            text=icon,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=color,
            width=18,
        ).pack(side="left", padx=(0, 4))

        lbl = ctk.CTkLabel(
            frame,
            text=text,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#E2E8F0",
        )
        lbl.pack(side="left")
        return lbl

    def _make_icon_btn(
        self,
        parent,
        symbol: str,
        color: str,
        command: Callable[[], None],
    ) -> ctk.CTkButton:
        btn = ctk.CTkButton(
            parent,
            text=symbol,
            width=34,
            height=34,
            corner_radius=6,
            fg_color="#151B26",
            hover_color="#242E42",
            border_width=1,
            border_color="#263248",
            text_color=color,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=command,
        )
        btn.pack(side="left", padx=3)
        return btn

    def update_telemetry(self, overview: dict) -> None:
        host = str(overview.get("hostname", "PC")).upper()
        cpu = str(overview.get("cpu_name", "CPU"))
        if len(cpu) > 22:
            cpu = cpu[:22] + "..."

        ram_total = overview.get("ram_total_gb", 0)
        os_name = str(overview.get("os_short") or overview.get("os", "Windows")).split("(")[0].strip()
        uptime = str(overview.get("uptime", "Up 0m"))

        self.chip_host.configure(text=host)
        self.chip_cpu.configure(text=cpu)
        self.chip_ram.configure(text=f"{ram_total} GB RAM")
        self.chip_os.configure(text=os_name)
        self.chip_up.configure(text=uptime)

    def set_theme_icon(self, is_dark: bool) -> None:
        self.btn_theme.configure(text="☀" if is_dark else "🌙")

    def set_update_available(self, available: bool) -> None:
        self.btn_update.configure(
            text="Update!" if available else "Update",
            text_color="#4ADE80" if available else "#94A3B8",
        )
