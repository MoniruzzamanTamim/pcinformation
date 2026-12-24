from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import webbrowser
import customtkinter as ctk
from PIL import Image, ImageOps
from collectors import collect_system_info, format_uptime
from collectors.security_info import WindowsSecurityStatus, collect_windows_security_status
from ui.dashboard import DashboardView
from ui.network import NetworkView
from ui.top_bar import TopTelemetryBar
from ui.update_view import UpdateView
from ui.security_view import SecurityOverviewView
from ui.updater import (
    APP_VERSION,
    ReleaseInfo,
    UpdateError,
    download_release_asset,
    fetch_latest_release,
    is_newer_version,
    launch_update,
    read_update_failure,
)

ctk.set_appearance_mode("dark")


class HardwareApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("TAMIM PC INFORMATION - System Information")
        self.geometry("1220x780")
        self.minsize(1000, 640)
        self.configure(fg_color="#050816")

        self.data: dict = {}
        self.active_tab = "RAM"
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        self._latest_release: ReleaseInfo | None = None
        self._update_checking = False
        self._update_installing = False
        self._update_view: UpdateView | None = None
        self._security_view: SecurityOverviewView | None = None
        self._startup_update_failure = (
            read_update_failure(Path(sys.executable))
            if getattr(sys, "frozen", False)
            else None
        )
        self._update_error = self._startup_update_failure

        self._build_layout()
        self._bind_mousewheel()
        self.refresh_data()
        self._schedule_uptime_tick()
        self.after(1200, self.check_for_updates)

    def _build_layout(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=0, column=1, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        self.top_bar = TopTelemetryBar(
            body,
            on_info=lambda: self.switch_tab("About"),
            on_settings=lambda: self.switch_tab("Motherboard & BIOS"),
            on_reset_view=self._reset_window_geometry,
            on_refresh=self.refresh_data,
            on_toggle_theme=self._toggle_theme,
            on_updates=lambda: self.switch_tab("Updates"),
        )
        self.top_bar.grid(row=0, column=0, sticky="ew")

        sidebar = ctk.CTkFrame(self, width=220, fg_color="#0F172A", corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        logo_path = Path(__file__).resolve().parents[1] / "Image" / "logo.png"
        self.logo_image = self._load_ctk_image(logo_path, (32, 32))

        title = ctk.CTkLabel(
            sidebar,
            image=self.logo_image,
            text="PC INFO",
            compound="top",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#22D3EE",
        )
        title.pack(pady=(22, 4))

        subtitle = ctk.CTkLabel(
            sidebar,
            text="Hardware Monitor",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        )
        subtitle.pack(pady=(0, 16))

        menu_items = [
            ("Dashboard", "◈"),
            ("CPU", "▦"),
            ("RAM", "▤"),
            ("Screens", "▣"),
            ("Network", "⌁"),
            ("Storage", "⛁"),
            ("Storage Health", "♥"),
            ("Motherboard & BIOS", "⚙"),
            ("Updates", "⇧"),
            ("About", "ⓘ"),
        ]
        for name, icon in menu_items:
            btn = ctk.CTkButton(
                sidebar,
                text=f"{icon}  {name}",
                anchor="w",
                height=38,
                fg_color="transparent",
                hover_color="#1E293B",
                text_color="#E2E8F0",
                command=lambda n=name: self.switch_tab(n),
            )
            btn.pack(fill="x", padx=14, pady=3)
            self.nav_buttons[name] = btn

        ctk.CTkButton(
            sidebar,
            text="↻  Refresh",
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=self.refresh_data,
        ).pack(fill="x", padx=14, pady=(24, 6))

        ctk.CTkButton(
            sidebar,
            text="⇩  Export JSON",
            fg_color="#1E293B",
            hover_color="#334155",
            text_color="#FACC15",
            command=self.export_json,
        ).pack(fill="x", padx=14, pady=4)

        main = ctk.CTkFrame(body, fg_color="#050816", corner_radius=0)
        main.grid(row=1, column=0, sticky="nsew", padx=18, pady=16)
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(main, fg_color="#0F172A", corner_radius=12)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        self.header_icon = ctk.CTkLabel(
            header,
            text="▤",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#C084FC",
        )
        self.header_icon.pack(side="left", padx=(18, 8), pady=12)

        self.header_title = ctk.CTkLabel(
            header,
            text="Memory Information",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#F8FAFC",
        )
        self.header_title.pack(side="left", pady=12)

        self.status_label = ctk.CTkLabel(
            header,
            text="Loading...",
            font=ctk.CTkFont(size=12),
            text_color="#22D3EE",
        )
        self.status_label.pack(side="right", padx=18)

        self.content = ctk.CTkScrollableFrame(
            main,
            fg_color="#0B0F17",
            corner_radius=12,
            scrollbar_button_color="#334155",
            scrollbar_button_hover_color="#475569",
        )
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)

        self._highlight_nav()

    @staticmethod
    def _load_ctk_image(
        image_path: Path,
        size: tuple[int, int],
        centering: tuple[float, float] = (0.5, 0.5),
    ) -> ctk.CTkImage:
        with Image.open(image_path) as source:
            resized = ImageOps.fit(source.convert("RGBA"), size, centering=centering)
        return ctk.CTkImage(light_image=resized, dark_image=resized, size=size)

    def _bind_mousewheel(self) -> None:
        def _on_wheel(event) -> None:
            try:
                canvas = self.content._parent_canvas
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        self.bind_all("<MouseWheel>", _on_wheel)

    def _highlight_nav(self) -> None:
        for name, btn in self.nav_buttons.items():
            if name == self.active_tab:
                btn.configure(fg_color="#164E63", text_color="#22D3EE")
            else:
                btn.configure(fg_color="transparent", text_color="#E2E8F0")

    def switch_tab(self, name: str) -> None:
        self.active_tab = name
        self._highlight_nav()
        self.render_tab()

    def refresh_data(self) -> None:
        self.status_label.configure(text="Scanning hardware...")

        def worker() -> None:
            info = collect_system_info()
            self.after(0, lambda: self._on_data_ready(info))

        threading.Thread(target=worker, daemon=True).start()

    def _on_data_ready(self, info: dict) -> None:
        self.data = info
        self.top_bar.update_telemetry(info.get("overview", {}))
        self.status_label.configure(text="Updated")
        self.render_tab()

    def check_for_updates(self) -> None:
        if self._update_checking or self._update_installing:
            return
        self._update_checking = True
        self._update_error = None
        self._sync_update_view()

        def worker() -> None:
            try:
                release = fetch_latest_release()
            except UpdateError as exc:
                self.after(0, lambda message=str(exc): self._on_update_check_failed(message))
            else:
                self.after(0, lambda result=release: self._on_update_check_complete(result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_check_complete(self, release: ReleaseInfo) -> None:
        self._update_checking = False
        self._latest_release = release
        self._update_error = self._startup_update_failure
        available = is_newer_version(release.version)
        self.top_bar.set_update_available(available)
        self._sync_update_view()

    def _on_update_check_failed(self, message: str) -> None:
        self._update_checking = False
        self._update_error = message
        self._sync_update_view()

    def _render_updates_section(self) -> None:
        self._update_view = UpdateView(
            self.content,
            on_check=self.check_for_updates,
            on_install=self.install_update,
            on_open_release=self.open_release_page,
            is_frozen=getattr(sys, "frozen", False),
        )
        self._update_view.pack(fill="x", expand=True)
        self._sync_update_view()

    def _sync_update_view(self) -> None:
        view = self._update_view
        if view is None or not view.winfo_exists():
            return
        if self._update_checking:
            view.set_checking()
        elif self._latest_release is not None:
            if self._update_installing:
                view.set_installing(self._latest_release)
            else:
                view.set_release(self._latest_release, error=self._update_error)
        elif self._update_error:
            view.set_error(self._update_error)
        else:
            view.set_idle()

    def open_release_page(self) -> None:
        url = (
            self._latest_release.page_url
            if self._latest_release is not None
            else "https://github.com/MoniruzzamanTamim/pcinformation/releases/latest"
        )
        webbrowser.open(url)

    def install_update(self) -> None:
        release = self._latest_release
        if release is None or not is_newer_version(release.version):
            self._update_error = "Check for a newer release before installing."
            self._sync_update_view()
            return
        if not getattr(sys, "frozen", False):
            self._update_error = "Run the packaged CPUZX-PY.exe to install updates."
            self._sync_update_view()
            return

        self._update_installing = True
        self._update_error = None
        self._sync_update_view()
        executable = Path(sys.executable).resolve()
        staged_executable = executable.with_name("CPUZX-PY.update.exe")

        def worker() -> None:
            try:
                staged = download_release_asset(release, staged_executable)
                launch_update(staged, executable, os.getpid())
            except UpdateError as exc:
                self.after(0, lambda message=str(exc): self._on_update_install_failed(message))
            else:
                self.after(0, self._on_update_ready_to_restart)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_install_failed(self, message: str) -> None:
        self._update_installing = False
        self._update_error = message
        self._sync_update_view()

    def _on_update_ready_to_restart(self) -> None:
        if (
            self._update_view is not None
            and self._update_view.winfo_exists()
            and self._latest_release is not None
        ):
            self._update_view.set_installing(self._latest_release)
            self._update_view.status_label.configure(
                text="Update verified. Restarting the app..."
            )
        self.after(1000, self.destroy)

    def _schedule_uptime_tick(self) -> None:
        if self.data.get("overview"):
            self.data["overview"]["uptime"] = format_uptime()
            self.top_bar.update_telemetry(self.data["overview"])
        self.after(15000, self._schedule_uptime_tick)

    def _reset_window_geometry(self) -> None:
        self.geometry("1220x780")

    def _toggle_theme(self) -> None:
        current = ctk.get_appearance_mode().lower()
        to_dark = current != "dark"
        ctk.set_appearance_mode("dark" if to_dark else "light")
        self.top_bar.set_theme_icon(to_dark)

    def _clear_content(self) -> None:
        self._update_view = None
        self._security_view = None
        for widget in self.content.winfo_children():
            widget.destroy()

    @staticmethod
    def _format_storage_size(size_gb: float) -> str:
        if size_gb >= 1024:
            return f"{size_gb / 1024:.2f} TB"
        return f"{size_gb:.2f} GB"

    def _render_app_overview(self) -> None:
        card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(
            card,
            text="App Overview",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            card,
            text=f"CPUZX-PY version: v{APP_VERSION}",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#38BDF8",
        ).pack(anchor="w", padx=16, pady=(0, 6))
        ctk.CTkLabel(
            card,
            text=(
                "A Windows desktop utility for viewing CPU, memory, displays, network "
                "adapters, storage, and drive health. Hardware details are collected and "
                "shown locally; the optional JSON report may contain device identifiers "
                "and network addresses."
            ),
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 14))

    def _render_app_security_notes(self) -> None:
        card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(
            card,
            text="App Security Review",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            card,
            text="Known security considerations (not a full vulnerability scan):",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#FBBF24",
        ).pack(anchor="w", padx=16, pady=(0, 5))

        notes = [
            (
                "Administrator access",
                "The app requests Administrator permission at startup for drive-health details "
                "and then runs with elevated permissions.",
            ),
            (
                "Updates",
                "The updater checks GitHub over HTTPS and verifies the release asset's SHA-256 "
                "digest. It does not independently verify a publisher code-signing signature.",
            ),
            (
                "Data privacy",
                "Hardware data is not uploaded by the app. Exported JSON can contain serial "
                "numbers, MAC addresses, and IP addresses; share it carefully.",
            ),
        ]
        for label, description in notes:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(
                row,
                text=f"{label}:",
                width=145,
                anchor="w",
                text_color="#94A3B8",
            ).pack(side="left", anchor="n")
            ctk.CTkLabel(
                row,
                text=description,
                anchor="w",
                text_color="#CBD5E1",
                wraplength=680,
                justify="left",
            ).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            card,
            text="This summary describes known app behavior; it does not certify the app as vulnerability-free.",
            font=ctk.CTkFont(size=10),
            text_color="#94A3B8",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(8, 14))

    def _render_windows_security_overview(self) -> None:
        self._security_view = SecurityOverviewView(
            self.content,
            on_refresh=self._refresh_windows_security_status,
        )
        self._security_view.pack(fill="x", padx=10, pady=6)
        self._refresh_windows_security_status()

    def _refresh_windows_security_status(self) -> None:
        view = self._security_view
        if view is None or self.active_tab != "About":
            return
        view.set_checking()

        def worker() -> None:
            status = collect_windows_security_status()
            self.after(0, lambda: self._show_windows_security_status(view, status))

        threading.Thread(target=worker, daemon=True).start()

    def _show_windows_security_status(
        self,
        view: SecurityOverviewView,
        status: WindowsSecurityStatus,
    ) -> None:
        if self._security_view is view and self.active_tab == "About" and view.winfo_exists():
            view.set_result(status)

    def _render_motherboard_section(
        self,
        motherboard: dict,
        bios: dict,
        chassis: dict,
        system_slots: list[dict],
        memory_modules: list[dict],
    ) -> None:
        overview = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#374151",
        )
        overview.pack(fill="x", padx=10, pady=(10, 14))

        title_row = ctk.CTkFrame(overview, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(12, 10))
        ctk.CTkLabel(
            title_row,
            text="⛁",
            font=ctk.CTkFont(size=25, weight="bold"),
            text_color="#F97316",
        ).pack(side="left", padx=(0, 12))
        title_stack = ctk.CTkFrame(title_row, fg_color="transparent")
        title_stack.pack(side="left")
        ctk.CTkLabel(
            title_stack,
            text=motherboard.get("product", "Motherboard"),
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_stack,
            text=motherboard.get("manufacturer", "N/A"),
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        stats_row = ctk.CTkFrame(overview, fg_color="transparent")
        stats_row.pack(fill="x", padx=12, pady=(0, 12))
        stats_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="board_stats")
        stats = [
            ("☷", "Version", motherboard.get("version", "N/A"), "#1A253A", "#3B82F6"),
            ("▥", "Serial", motherboard.get("serial", "N/A"), "#241A3A", "#A78BFA"),
            ("✔", "Status", motherboard.get("status", "N/A"), "#152B22", "#22C55E"),
            ("◉", "Tag", motherboard.get("tag", "Base Board"), "#20242D", "#94A3B8"),
        ]
        for col, (icon, label, value, bg, accent) in enumerate(stats):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=bg,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(
                row=0,
                column=col,
                sticky="ew",
                padx=(0 if col == 0 else 5, 0 if col == 3 else 5),
            )
            ctk.CTkLabel(
                card,
                text=icon,
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(10, 8), pady=10)
            text = ctk.CTkFrame(card, fg_color="transparent")
            text.pack(side="left", fill="x", expand=True, pady=8)
            ctk.CTkLabel(text, text=label, text_color="#CBD5E1", font=ctk.CTkFont(size=10)).pack(anchor="w")
            ctk.CTkLabel(
                text,
                text=str(value),
                text_color=accent,
                font=ctk.CTkFont(size=14, weight="bold"),
                anchor="w",
            ).pack(anchor="w")

        def add_details_panel(
            title: str,
            left_fields: list[tuple[str, str]],
            right_fields: list[tuple[str, str]],
        ) -> None:
            panel = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            panel.pack(fill="x", padx=10, pady=(4, 10))
            ctk.CTkLabel(
                panel,
                text=title,
                font=ctk.CTkFont(size=15, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w", padx=18, pady=(14, 8))

            columns = ctk.CTkFrame(panel, fg_color="transparent")
            columns.pack(fill="x", padx=18, pady=(0, 16))
            columns.grid_columnconfigure((0, 1), weight=1, uniform="board_detail")
            for col, fields in enumerate((left_fields, right_fields)):
                for row_index, (label, value) in enumerate(fields):
                    row = ctk.CTkFrame(columns, fg_color="transparent")
                    row.grid(row=row_index, column=col, sticky="ew", pady=4, padx=(0 if col == 0 else 18, 0))
                    ctk.CTkLabel(
                        row,
                        text=f"{label}:",
                        width=130,
                        anchor="w",
                        text_color="#94A3B8",
                    ).pack(side="left")
                    ctk.CTkLabel(
                        row,
                        text=str(value),
                        anchor="w",
                        text_color="#F1F5F9",
                        font=ctk.CTkFont(weight="bold"),
                        wraplength=300,
                        justify="left",
                    ).pack(side="left", fill="x", expand=True)

        add_details_panel(
            "Motherboard Details",
            [
                ("Manufacturer", motherboard.get("manufacturer", "N/A")),
                ("Product", motherboard.get("product", "N/A")),
                ("Version", motherboard.get("version", "N/A")),
                ("Serial Number", motherboard.get("serial", "N/A")),
            ],
            [
                ("Status", motherboard.get("status", "N/A")),
                ("Primary Bus", motherboard.get("primary_bus", "N/A")),
                ("Secondary Bus", motherboard.get("secondary_bus", "N/A")),
            ],
        )
        add_details_panel(
            "BIOS Information",
            [
                ("Manufacturer", bios.get("vendor", "N/A")),
                ("Name", bios.get("name", "N/A")),
                ("Version", bios.get("version", "N/A")),
                ("Release Date", bios.get("release_date", "N/A")),
            ],
            [
                ("SMBIOS Version", bios.get("smbios_version", "N/A")),
                ("Serial Number", bios.get("serial", "N/A")),
                ("Status", bios.get("status", "N/A")),
                ("Primary BIOS", bios.get("primary", "N/A")),
            ],
        )
        add_details_panel(
            "Chassis Information",
            [
                ("Manufacturer", chassis.get("manufacturer", "N/A")),
                ("Chassis Type", chassis.get("type", "N/A")),
                ("Serial Number", chassis.get("serial", "N/A")),
            ],
            [
                ("Lock Present", chassis.get("lock_present", "N/A")),
                ("Security Status", chassis.get("security_status", "N/A")),
                ("Version", chassis.get("version", "N/A")),
            ],
        )

        slots_panel = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        slots_panel.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            slots_panel,
            text="System Slots",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=18, pady=(14, 8))
        if system_slots:
            for slot in system_slots:
                ctk.CTkLabel(
                    slots_panel,
                    text=f"{slot.get('designation', 'N/A')} - {slot.get('name', 'System Slot')} ({slot.get('usage', 'N/A')})",
                    anchor="w",
                    text_color="#E2E8F0",
                ).pack(anchor="w", padx=18, pady=5)
        else:
            ctk.CTkLabel(
                slots_panel,
                text="No system slot details returned by WMI.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=18, pady=(0, 14))
        if system_slots:
            ctk.CTkFrame(slots_panel, height=10, fg_color="transparent").pack()

        memory_panel = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        memory_panel.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            memory_panel,
            text="Memory Slots",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=18, pady=(14, 8))
        if memory_modules:
            for module in memory_modules:
                ctk.CTkLabel(
                    memory_panel,
                    text=(
                        f"{module.get('locator', 'DIMM')} - "
                        f"{module.get('capacity_label', 'N/A')} "
                        f"{module.get('type', 'RAM')} @ {module.get('speed', 'N/A')}"
                    ),
                    anchor="w",
                    text_color="#E2E8F0",
                ).pack(anchor="w", padx=18, pady=5)
        else:
            ctk.CTkLabel(
                memory_panel,
                text="No memory slot details returned by WMI.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=18, pady=(0, 14))
        if memory_modules:
            ctk.CTkFrame(memory_panel, height=10, fg_color="transparent").pack()

    def _render_storage_health_section(self, disks: list[dict], logical_drives: list[dict]) -> None:
        overview = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#374151",
        )
        overview.pack(fill="x", padx=10, pady=(10, 14))

        drive_types = {kind: sum(d.get("type") == kind for d in disks) for kind in ("SSD", "HDD")}
        other_count = len(disks) - sum(drive_types.values())
        type_summary = f"{drive_types['SSD']} SSD(s)  •  {drive_types['HDD']} HDD(s)"
        if other_count:
            type_summary += f"  •  {other_count} other drive(s)"
        health_counts = {
            "Healthy": sum(d.get("health_status") == "Healthy" for d in disks),
            "Warning": sum(d.get("health_status") == "Warning" for d in disks),
            "Unhealthy": sum(d.get("health_status") == "Unhealthy" for d in disks),
        }

        title_row = ctk.CTkFrame(overview, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(12, 10))
        ctk.CTkLabel(
            title_row,
            text="⛁",
            font=ctk.CTkFont(size=25, weight="bold"),
            text_color="#F59E0B",
        ).pack(side="left", padx=(0, 12))
        title_stack = ctk.CTkFrame(title_row, fg_color="transparent")
        title_stack.pack(side="left")
        ctk.CTkLabel(
            title_stack,
            text="Storage Overview",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_stack,
            text=(
                f"{type_summary}  •  Health status and reliability counters"
                if disks
                else "No physical drive details returned by WMI"
            ),
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        stats_row = ctk.CTkFrame(overview, fg_color="transparent")
        stats_row.pack(fill="x", padx=12, pady=(0, 12))
        stats_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="storage_stats")
        stats = [
            ("⛁", "Total Drives", str(len(disks)), "#1A253A", "#3B82F6"),
            ("✔", "Healthy", str(health_counts["Healthy"]), "#152B22", "#22C55E"),
            ("⚠", "Warning", str(health_counts["Warning"]), "#2D2414", "#F59E0B"),
            ("✖", "Critical", str(health_counts["Unhealthy"]), "#351B1D", "#EF4444"),
        ]

        for col, (icon, label, value, bg, accent) in enumerate(stats):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=bg,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(
                row=0,
                column=col,
                sticky="ew",
                padx=(0 if col == 0 else 5, 0 if col == 3 else 5),
            )
            ctk.CTkLabel(
                card,
                text=icon,
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(10, 8), pady=10)
            text = ctk.CTkFrame(card, fg_color="transparent")
            text.pack(side="left", pady=8)
            ctk.CTkLabel(text, text=label, text_color="#CBD5E1", font=ctk.CTkFont(size=10)).pack(anchor="w")
            ctk.CTkLabel(text, text=value, text_color=accent, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w")

        ctk.CTkLabel(
            self.content,
            text="Drive Health",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        if not disks:
            ctk.CTkLabel(
                self.content,
                text="No physical drive details are available.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=16, pady=(0, 12))

        for disk in disks:
            health = str(disk.get("health_status", "Unknown"))
            health_color = {
                "Healthy": "#22C55E",
                "Warning": "#F59E0B",
                "Unhealthy": "#EF4444",
            }.get(health, "#64748B")
            health_background = {
                "Healthy": "#153424",
                "Warning": "#382B14",
                "Unhealthy": "#3A1B1D",
            }.get(health, "#20242D")
            health_icon = {
                "Healthy": "✓",
                "Warning": "!",
                "Unhealthy": "×",
            }.get(health, "?")
            volumes = ", ".join(disk.get("volumes", [])) or "No mounted volumes"

            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            card.pack(fill="x", padx=10, pady=7)

            head = ctk.CTkFrame(card, fg_color="#20242D", corner_radius=0)
            head.pack(fill="x")
            ctk.CTkLabel(
                head,
                text="⛁",
                font=ctk.CTkFont(size=23, weight="bold"),
                text_color="#3B82F6",
            ).pack(side="left", padx=(12, 8), pady=8)
            heading = ctk.CTkFrame(head, fg_color="transparent")
            heading.pack(side="left", fill="x", expand=True, pady=7)
            ctk.CTkLabel(
                heading,
                text=disk.get("model", "Physical Drive"),
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w")
            ctk.CTkLabel(
                heading,
                text=f"{volumes}  •  {disk.get('type', 'Drive')}  •  {disk.get('interface', 'N/A')}  •  S/N: {disk.get('serial', 'N/A')}",
                font=ctk.CTkFont(size=11),
                text_color="#CBD5E1",
            ).pack(anchor="w", pady=(3, 0))
            ctk.CTkLabel(
                head,
                text=health.upper(),
                fg_color=health_background,
                text_color=health_color,
                corner_radius=5,
                font=ctk.CTkFont(size=11, weight="bold"),
                padx=12,
                pady=5,
            ).pack(side="right", padx=14)

            body = ctk.CTkFrame(card, fg_color="transparent")
            body.pack(fill="x", padx=12, pady=(10, 8))

            ctk.CTkLabel(
                body,
                text=f"{health_icon}\n{health.upper()}",
                width=92,
                height=92,
                fg_color=health_background,
                text_color=health_color,
                corner_radius=46,
                font=ctk.CTkFont(size=12, weight="bold"),
            ).pack(side="left", padx=(0, 12))

            metrics = ctk.CTkFrame(body, fg_color="transparent")
            metrics.pack(side="left", fill="x", expand=True)
            metrics.grid_columnconfigure((0, 1, 2), weight=1, uniform="disk_metrics")

            def show_value(value: object, suffix: str = "") -> str:
                if value is None or value == "":
                    return "N/A"
                return f"{value}{suffix}"

            wear = disk.get("wear_percent")
            try:
                wear_value = float(wear)
                life_remaining = f"{max(0, min(100, 100 - wear_value)):.0f}%"
            except (TypeError, ValueError):
                life_remaining = "N/A"

            read_errors = show_value(disk.get("read_errors_uncorrected"))
            write_errors = show_value(disk.get("write_errors_uncorrected"))
            metric_items = [
                ("Power-On Hours", show_value(disk.get("power_on_hours"), " h"), "#3B82F6"),
                ("Total Writes", show_value(disk.get("total_writes")), "#A78BFA"),
                ("Temperature", show_value(disk.get("temperature_c"), " °C"), "#F59E0B"),
                ("Uncorrected Errors", f"Read {read_errors} / Write {write_errors}", "#F59E0B"),
                ("Est. Life Remaining", life_remaining, "#22C55E"),
                ("Capacity", self._format_storage_size(float(disk.get("size_gb", 0) or 0)), "#F59E0B"),
            ]
            for index, (label, value, accent) in enumerate(metric_items):
                metric_card = ctk.CTkFrame(
                    metrics,
                    fg_color="#20242D",
                    corner_radius=5,
                    border_width=1,
                    border_color=accent,
                )
                metric_card.grid(
                    row=index // 3,
                    column=index % 3,
                    sticky="ew",
                    padx=(0 if index % 3 == 0 else 5, 5),
                    pady=(0, 5),
                )
                ctk.CTkLabel(
                    metric_card,
                    text=label,
                    font=ctk.CTkFont(size=10),
                    text_color="#94A3B8",
                ).pack(anchor="w", padx=8, pady=(5, 1))
                ctk.CTkLabel(
                    metric_card,
                    text=value,
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color=accent,
                ).pack(anchor="w", padx=8, pady=(0, 5))

            reliability_error = disk.get("reliability_error")
            if reliability_error:
                ctk.CTkLabel(
                    card,
                    text=f"Reliability counters unavailable: {reliability_error}",
                    text_color="#FBBF24",
                    wraplength=850,
                    justify="left",
                ).pack(anchor="w", padx=18, pady=(0, 8))

            if disk.get("volume_total_bytes"):
                volume_total = int(disk["volume_total_bytes"])
                volume_free = int(disk.get("volume_free_bytes", 0) or 0)
                volume_used_pct = float(disk.get("volume_used_pct", 0) or 0)
                volume_used_gb = (volume_total - volume_free) / (1024**3)
                volume_free_gb = volume_free / (1024**3)
                volume_total_gb = volume_total / (1024**3)
                ctk.CTkLabel(
                    card,
                    text=(
                        f"Storage  •  Used: {volume_used_gb:.2f} GB  /  "
                        f"Free: {volume_free_gb:.2f} GB  /  "
                        f"Total: {volume_total_gb:.2f} GB"
                    ),
                    font=ctk.CTkFont(size=10),
                    text_color="#CBD5E1",
                ).pack(anchor="w", padx=18, pady=(0, 4))
                usage_bar = ctk.CTkProgressBar(
                    card,
                    height=9,
                    progress_color="#F59E0B" if volume_used_pct >= 80 else "#22C55E",
                    fg_color="#3F3F46",
                    corner_radius=3,
                )
                usage_bar.set(min(max(volume_used_pct / 100, 0), 1))
                usage_bar.pack(fill="x", padx=18, pady=(0, 10))

        ctk.CTkLabel(
            self.content,
            text="Logical Drives (Partitions)",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(12, 8))

        for drive in logical_drives:
            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            card.pack(fill="x", padx=10, pady=7)
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=10)
            ctk.CTkLabel(
                row,
                text=drive.get("drive", "?"),
                width=48,
                height=42,
                fg_color="#3B82F6",
                corner_radius=4,
                text_color="#FFFFFF",
                font=ctk.CTkFont(size=15, weight="bold"),
            ).pack(side="left", padx=(0, 10))

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(
                info,
                text=drive.get("name", "Local Disk"),
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w")
            ctk.CTkLabel(
                info,
                text=drive.get("type", "Unknown"),
                font=ctk.CTkFont(size=11),
                text_color="#94A3B8",
            ).pack(anchor="w", pady=(2, 0))
            ctk.CTkLabel(
                info,
                text=(
                    f"{self._format_storage_size(float(drive.get('total_gb', 0) or 0))}  •  "
                    f"{float(drive.get('free_gb', 0) or 0):.2f} GB free  •  "
                    f"{float(drive.get('used_pct', 0) or 0):.1f}% used"
                ),
                font=ctk.CTkFont(size=11),
                text_color="#E2E8F0",
            ).pack(anchor="w", pady=(4, 6))
            usage_bar = ctk.CTkProgressBar(
                info,
                height=10,
                progress_color="#F59E0B" if float(drive.get("used_pct", 0) or 0) >= 80 else "#22C55E",
                fg_color="#3F3F46",
                corner_radius=2,
            )
            usage_bar.set(min(max(float(drive.get("used_pct", 0) or 0) / 100, 0), 1))
            usage_bar.pack(fill="x", pady=(0, 1))

        if not logical_drives:
            ctk.CTkLabel(
                self.content,
                text="No logical drive usage information is available.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=16, pady=(0, 12))

        for error in self.data.get("storage_errors", []):
            ctk.CTkLabel(
                self.content,
                text=f"Storage warning: {error}",
                text_color="#FBBF24",
                wraplength=850,
                justify="left",
            ).pack(anchor="w", padx=14, pady=3)

    def _render_storage_section(self, disks: list[dict], logical_drives: list[dict]) -> None:
        overview = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#374151",
        )
        overview.pack(fill="x", padx=10, pady=(10, 14))

        drive_types = {kind: sum(d.get("type") == kind for d in disks) for kind in ("SSD", "HDD")}
        other_count = len(disks) - sum(drive_types.values())
        type_summary = f"{drive_types['SSD']} SSD(s)  •  {drive_types['HDD']} HDD(s)"
        if other_count:
            type_summary += f"  •  {other_count} other drive(s)"

        title_row = ctk.CTkFrame(overview, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(12, 10))
        ctk.CTkLabel(
            title_row,
            text="⛁",
            font=ctk.CTkFont(size=25, weight="bold"),
            text_color="#F59E0B",
        ).pack(side="left", padx=(0, 12))
        title_stack = ctk.CTkFrame(title_row, fg_color="transparent")
        title_stack.pack(side="left")
        ctk.CTkLabel(
            title_stack,
            text="Storage Overview",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_stack,
            text=type_summary if disks else "No physical drive details returned by WMI",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        physical_capacity = sum(float(d.get("size_gb", 0) or 0) for d in disks)
        total_bytes = sum(int(d.get("total_bytes", 0) or 0) for d in logical_drives)
        free_bytes = sum(
            int(d.get("free_bytes", float(d.get("free_gb", 0) or 0) * (1024**3)))
            for d in logical_drives
        )
        used_pct = ((total_bytes - free_bytes) / total_bytes * 100) if total_bytes else 0.0
        free_gb = free_bytes / (1024**3)

        stats_row = ctk.CTkFrame(overview, fg_color="transparent")
        stats_row.pack(fill="x", padx=12, pady=(0, 12))
        stats_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="storage_stats")
        stats = [
            ("⛁", "Total Drives", str(len(disks)), "#1A253A", "#3B82F6"),
            ("⛁", "Total Capacity", self._format_storage_size(physical_capacity), "#241A3A", "#A78BFA"),
            ("✔", "Free Space", f"{free_gb:.1f} GB", "#152B22", "#22C55E"),
            ("⌁", "Used", f"{used_pct:.1f}%", "#152B22", "#22C55E"),
        ]

        for col, (icon, label, value, bg, accent) in enumerate(stats):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=bg,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(
                row=0,
                column=col,
                sticky="ew",
                padx=(0 if col == 0 else 5, 0 if col == 3 else 5),
            )
            ctk.CTkLabel(
                card,
                text=icon,
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(10, 8), pady=10)
            text = ctk.CTkFrame(card, fg_color="transparent")
            text.pack(side="left", pady=8)
            ctk.CTkLabel(text, text=label, text_color="#CBD5E1", font=ctk.CTkFont(size=10)).pack(anchor="w")
            ctk.CTkLabel(text, text=value, text_color=accent, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w")

        ctk.CTkLabel(
            self.content,
            text="Physical Drives",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        if not disks:
            ctk.CTkLabel(
                self.content,
                text="No physical drive details are available.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=16, pady=(0, 12))

        for index, disk in enumerate(disks, start=1):
            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            card.pack(fill="x", padx=10, pady=7)

            head = ctk.CTkFrame(card, fg_color="#20242D", corner_radius=0)
            head.pack(fill="x")
            ctk.CTkLabel(
                head,
                text="⛁",
                font=ctk.CTkFont(size=23, weight="bold"),
                text_color="#3B82F6",
            ).pack(side="left", padx=(12, 8), pady=8)
            heading = ctk.CTkFrame(head, fg_color="transparent")
            heading.pack(side="left", fill="x", expand=True, pady=7)
            ctk.CTkLabel(
                heading,
                text=f"Drive #{index} - {disk.get('model', 'Physical Drive')}",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w")
            badges = ctk.CTkFrame(heading, fg_color="transparent")
            badges.pack(anchor="w", pady=(3, 0))
            for label, color in (
                (disk.get("type", "Drive"), "#2563EB"),
                (self._format_storage_size(float(disk.get("size_gb", 0) or 0)), "#2563EB"),
                (disk.get("interface", "N/A"), "#F59E0B"),
            ):
                ctk.CTkLabel(
                    badges,
                    text=label,
                    fg_color=color,
                    text_color="#FFFFFF",
                    corner_radius=4,
                    font=ctk.CTkFont(size=10, weight="bold"),
                    padx=7,
                    pady=2,
                ).pack(side="left", padx=(0, 5))

            details = ctk.CTkFrame(card, fg_color="transparent")
            details.pack(fill="x", padx=18, pady=(8, 14))
            details.grid_columnconfigure((0, 1), weight=1, uniform="drive_detail")
            columns = (
                [
                    ("Model:", disk.get("model", "N/A")),
                    ("Serial Number:", disk.get("serial", "N/A")),
                    ("Firmware:", disk.get("firmware", "N/A")),
                    ("Status:", disk.get("status", "N/A")),
                ],
                [
                    ("Interface:", disk.get("interface", "N/A")),
                    ("Partitions:", str(disk.get("partitions", 0))),
                    ("Sectors:", disk.get("sectors", "N/A")),
                ],
            )
            for col, fields in enumerate(columns):
                for row_index, (label, value) in enumerate(fields):
                    row = ctk.CTkFrame(details, fg_color="transparent")
                    row.grid(row=row_index, column=col, sticky="w", pady=2, padx=(0 if col == 0 else 18, 0))
                    ctk.CTkLabel(row, text=label, width=120, anchor="w", text_color="#94A3B8").pack(side="left")
                    ctk.CTkLabel(
                        row,
                        text=str(value),
                        anchor="w",
                        text_color="#F1F5F9",
                        font=ctk.CTkFont(weight="bold"),
                    ).pack(side="left")

        ctk.CTkLabel(
            self.content,
            text="Logical Drives (Partitions)",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(12, 8))

        for drive in logical_drives:
            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            card.pack(fill="x", padx=10, pady=7)
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=10)
            ctk.CTkLabel(
                row,
                text=drive.get("drive", "?"),
                width=48,
                height=42,
                fg_color="#3B82F6",
                corner_radius=4,
                text_color="#FFFFFF",
                font=ctk.CTkFont(size=15, weight="bold"),
            ).pack(side="left", padx=(0, 10))

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(
                info,
                text=drive.get("name", "Local Disk"),
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w")
            ctk.CTkLabel(
                info,
                text=drive.get("type", "Unknown"),
                font=ctk.CTkFont(size=11),
                text_color="#94A3B8",
            ).pack(anchor="w", pady=(2, 0))
            ctk.CTkLabel(
                info,
                text=(
                    f"{self._format_storage_size(float(drive.get('total_gb', 0) or 0))}  •  "
                    f"{float(drive.get('free_gb', 0) or 0):.2f} GB free  •  "
                    f"{float(drive.get('used_pct', 0) or 0):.1f}% used"
                ),
                font=ctk.CTkFont(size=11),
                text_color="#E2E8F0",
            ).pack(anchor="w", pady=(4, 6))
            usage_bar = ctk.CTkProgressBar(
                info,
                height=10,
                progress_color="#F59E0B" if float(drive.get("used_pct", 0) or 0) >= 80 else "#22C55E",
                fg_color="#3F3F46",
                corner_radius=2,
            )
            usage_bar.set(min(max(float(drive.get("used_pct", 0) or 0) / 100, 0), 1))
            usage_bar.pack(fill="x", pady=(0, 1))

        if not logical_drives:
            ctk.CTkLabel(
                self.content,
                text="No logical drive usage information is available.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=16, pady=(0, 12))

    def _render_cpu_section(self, ov: dict, details: dict) -> None:
        usage = float(ov.get("cpu_percent", 0) or 0)

        usage_card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#263248",
        )
        usage_card.pack(fill="x", padx=10, pady=(10, 14))

        usage_inner = ctk.CTkFrame(usage_card, fg_color="transparent")
        usage_inner.pack(fill="x", padx=18, pady=14)

        ctk.CTkLabel(
            usage_inner,
            text="▦",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#3B82F6",
        ).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(
            usage_inner,
            text="CPU",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#CBD5E1",
        ).pack(side="left")

        ctk.CTkLabel(
            usage_inner,
            text=f"{usage:.1f}%",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color="#60A5FA",
        ).pack(side="right")

        progress = ctk.CTkProgressBar(
            usage_card,
            height=12,
            progress_color="#2563EB",
            fg_color="#1E293B",
            corner_radius=4,
        )
        progress.set(min(max(usage / 100.0, 0.0), 1.0))
        progress.pack(fill="x", padx=18, pady=(0, 14))

        summary = ctk.CTkFrame(self.content, fg_color="transparent")
        summary.pack(fill="x", padx=10, pady=(0, 14))
        summary.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="cpu_stats")

        cpu_name = str(details.get("name") or ov.get("cpu_name", "N/A"))
        max_mhz = details.get("max_clock") or f"{ov.get('cpu_max_mhz', 0)} MHz"
        current_mhz = details.get("current_clock") or f"{ov.get('cpu_mhz', 0)} MHz"

        stats = [
            ("▦", "Cores", str(ov.get("cpu_cores_physical", 0)), "#1A253A", "#60A5FA"),
            ("▤", "Threads", str(ov.get("cpu_cores_logical", 0)), "#103039", "#34D399"),
            ("⚡", "Max Speed", max_mhz, "#2D2414", "#F97316"),
            ("◉", "Current", current_mhz, "#241A3A", "#A78BFA"),
        ]

        for col, (icon, label, value, bg, accent) in enumerate(stats):
            card = ctk.CTkFrame(
                summary,
                fg_color=bg,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 7, 0 if col == 3 else 7))

            ctk.CTkLabel(
                card,
                text=icon,
                font=ctk.CTkFont(size=22, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(14, 8), pady=12)

            text = ctk.CTkFrame(card, fg_color="transparent")
            text.pack(side="left", pady=10)
            ctk.CTkLabel(text, text=label, text_color="#CBD5E1", font=ctk.CTkFont(size=11)).pack(anchor="w")
            ctk.CTkLabel(text, text=value, text_color=accent, font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w")

        processor_card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#263248",
        )
        processor_card.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkLabel(
            processor_card,
            text=f"▦  {cpu_name}",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            processor_card,
            text="GenuineIntel" if "Intel" in cpu_name else str(details.get("manufacturer", "Processor")),
            text_color="#22C55E",
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=42, pady=(0, 12))

        ctk.CTkLabel(
            self.content,
            text="Processor Details",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(4, 8))

        table = ctk.CTkFrame(
            self.content,
            fg_color="#111827",
            corner_radius=8,
            border_width=1,
            border_color="#334155",
        )
        table.pack(fill="x", padx=10, pady=(0, 10))

        fields = [
            ("Processor ID", details.get("processor_id", "N/A")),
            ("Socket Designation", details.get("socket", "N/A")),
            ("CPU Name", cpu_name),
            ("Caption", details.get("caption", "N/A")),
            ("Manufacturer", details.get("manufacturer", "N/A")),
            ("Description", details.get("description", "N/A")),
            ("Device ID", details.get("device_id", "N/A")),
            ("Unique ID", details.get("unique_id", "N/A")),
            ("Version", details.get("version", "N/A")),
            ("Status", details.get("status", "N/A")),
            ("Address Width", details.get("address_width", "N/A")),
            ("Data Width", details.get("data_width", "N/A")),
            ("Architecture", details.get("architecture", ov.get("arch", "N/A"))),
            ("Max Clock Speed", max_mhz),
        ]

        for index, (key, value) in enumerate(fields):
            row = ctk.CTkFrame(
                table,
                fg_color="#1E293B" if index % 2 == 0 else "#111827",
                corner_radius=0,
            )
            row.pack(fill="x")
            ctk.CTkLabel(
                row,
                text=key,
                width=180,
                anchor="w",
                text_color="#FACC15",
                font=ctk.CTkFont(size=12),
            ).pack(side="left", padx=(10, 0), pady=7)
            ctk.CTkLabel(
                row,
                text=str(value),
                anchor="w",
                text_color="#E2E8F0",
                font=ctk.CTkFont(size=12),
            ).pack(side="left", padx=8, pady=7)

    def _render_screens_section(self, displays: list[dict], errors: list[str]) -> None:
        overview = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#374151",
        )
        overview.pack(fill="x", padx=10, pady=(10, 14))

        title_row = ctk.CTkFrame(overview, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(12, 10))
        ctk.CTkLabel(
            title_row,
            text="▣",
            font=ctk.CTkFont(size=25, weight="bold"),
            text_color="#22D3EE",
        ).pack(side="left", padx=(0, 12))
        title_stack = ctk.CTkFrame(title_row, fg_color="transparent")
        title_stack.pack(side="left")
        ctk.CTkLabel(
            title_stack,
            text="Connected Screens",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_stack,
            text=f"{len(displays)} connected display(s)",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        sizes = [
            float(display["size_inches"])
            for display in displays
            if display.get("size_inches") is not None
        ]
        connections = sorted(
            {
                str(display.get("connection", "Unknown"))
                for display in displays
                if display.get("connection") not in (None, "", "Unknown", "N/A")
            }
        )
        resolutions: list[tuple[int, int]] = []
        for display in displays:
            try:
                width, height = (
                    int(part.strip())
                    for part in str(display.get("resolution", "")).lower().split("x", 1)
                )
            except (TypeError, ValueError):
                continue
            resolutions.append((width, height))
        highest_resolution = (
            max(resolutions, key=lambda resolution: resolution[0] * resolution[1])
            if resolutions
            else None
        )

        stats_row = ctk.CTkFrame(overview, fg_color="transparent")
        stats_row.pack(fill="x", padx=12, pady=(0, 12))
        stats_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="display_stats")
        stats = [
            ("▣", "Displays", str(len(displays)), "#103039", "#22D3EE"),
            ("▤", "Largest Size", f'{max(sizes):g}"' if sizes else "N/A", "#241A3A", "#A78BFA"),
            (
                "⌗",
                "Highest Resolution",
                f"{highest_resolution[0]} x {highest_resolution[1]}" if highest_resolution else "N/A",
                "#1A253A",
                "#3B82F6",
            ),
            ("↔", "Connections", ", ".join(connections) or "Unknown", "#2D2414", "#F59E0B"),
        ]
        for column, (icon, label, value, background, accent) in enumerate(stats):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=background,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(
                row=0,
                column=column,
                sticky="ew",
                padx=(0 if column == 0 else 5, 0 if column == 3 else 5),
            )
            ctk.CTkLabel(
                card,
                text=icon,
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(10, 8), pady=10)
            text = ctk.CTkFrame(card, fg_color="transparent")
            text.pack(side="left", fill="x", expand=True, pady=8)
            ctk.CTkLabel(
                text,
                text=label,
                text_color="#CBD5E1",
                font=ctk.CTkFont(size=10),
            ).pack(anchor="w")
            ctk.CTkLabel(
                text,
                text=value,
                text_color=accent,
                font=ctk.CTkFont(size=13, weight="bold"),
                wraplength=140,
                anchor="w",
            ).pack(anchor="w")

        ctk.CTkLabel(
            self.content,
            text="Monitor Details",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        if not displays:
            ctk.CTkLabel(
                self.content,
                text="No connected monitor details were returned by Windows.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=16, pady=(0, 12))

        for index, display in enumerate(displays, start=1):
            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=8,
                border_width=1,
                border_color="#374151",
            )
            card.pack(fill="x", padx=10, pady=7)
            heading = ctk.CTkFrame(card, fg_color="#20242D", corner_radius=0)
            heading.pack(fill="x")
            ctk.CTkLabel(
                heading,
                text="▣",
                font=ctk.CTkFont(size=23, weight="bold"),
                text_color="#22D3EE",
            ).pack(side="left", padx=(12, 8), pady=8)
            ctk.CTkLabel(
                heading,
                text=f"Display {index} - {display.get('model', 'Monitor')}",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color="#F8FAFC",
            ).pack(side="left", fill="x", expand=True, pady=8)
            ctk.CTkLabel(
                heading,
                text=str(display.get("connection", "Unknown")),
                fg_color="#1E293B",
                text_color="#FACC15",
                corner_radius=5,
                font=ctk.CTkFont(size=11, weight="bold"),
                padx=10,
                pady=4,
            ).pack(side="right", padx=14)

            details = ctk.CTkFrame(card, fg_color="transparent")
            details.pack(fill="x", padx=18, pady=(8, 14))
            details.grid_columnconfigure((0, 1), weight=1, uniform="display_detail")
            size_inches = display.get("size_inches")
            size_text = f'{size_inches:g}"' if size_inches is not None else "N/A"
            columns = (
                [
                    ("Name:", display.get("name", "N/A")),
                    ("Model:", display.get("model", "N/A")),
                    ("Manufacturer:", display.get("manufacturer", "N/A")),
                ],
                [
                    ("Physical Size:", size_text),
                    ("Serial Number:", display.get("serial", "N/A")),
                    ("Resolution:", display.get("resolution", "N/A")),
                    ("Refresh Rate:", display.get("refresh_rate", "N/A")),
                ],
            )
            for column, fields in enumerate(columns):
                for row_index, (label, value) in enumerate(fields):
                    row = ctk.CTkFrame(details, fg_color="transparent")
                    row.grid(
                        row=row_index,
                        column=column,
                        sticky="ew",
                        pady=3,
                        padx=(0 if column == 0 else 18, 0),
                    )
                    ctk.CTkLabel(
                        row,
                        text=label,
                        width=125,
                        anchor="w",
                        text_color="#94A3B8",
                    ).pack(side="left")
                    ctk.CTkLabel(
                        row,
                        text=str(value),
                        anchor="w",
                        text_color="#F1F5F9",
                        font=ctk.CTkFont(weight="bold"),
                        wraplength=300,
                        justify="left",
                    ).pack(side="left", fill="x", expand=True)

        for error in errors:
            ctk.CTkLabel(
                self.content,
                text=f"Some monitor information could not be collected: {error}",
                text_color="#FBBF24",
                wraplength=850,
                justify="left",
            ).pack(anchor="w", padx=16, pady=(4, 8))

    def _render_memory_section(self, ov: dict, modules: list[dict]) -> None:
        # 1) Memory Overview Box
        overview_box = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#262D3B",
        )
        overview_box.pack(fill="x", padx=10, pady=(10, 14))

        top_row = ctk.CTkFrame(overview_box, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(14, 10))

        ctk.CTkLabel(
            top_row,
            text="▤",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color="#C084FC",
        ).pack(side="left", padx=(0, 12))

        title_stack = ctk.CTkFrame(top_row, fg_color="transparent")
        title_stack.pack(side="left")

        ctk.CTkLabel(
            title_stack,
            text="Memory Overview",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_stack,
            text=f"{len(modules)} Memory Module(s) Installed",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        # 3 Stat Cards
        stats_row = ctk.CTkFrame(overview_box, fg_color="transparent")
        stats_row.pack(fill="x", padx=16, pady=(0, 16))
        stats_row.grid_columnconfigure((0, 1, 2), weight=1, uniform="mem_stats")

        total_gb = ov.get("ram_total_gb", 0)
        avail_gb = ov.get("ram_available_gb", 0)
        used_gb = ov.get("ram_used_gb", 0)
        used_pct = ov.get("ram_percent", 0)

        stat_defs = [
            ("▤", "Total Physical Memory", f"{total_gb} GB", "#1A253A", "#38BDF8"),
            ("✔", "Available Memory", f"{avail_gb} GB", "#152B22", "#22C55E"),
            ("⚡", "Used Memory", f"{used_gb} GB ({used_pct}%)", "#2D2414", "#F59E0B"),
        ]

        for col, (icon, label, value, bg, accent) in enumerate(stat_defs):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=bg,
                corner_radius=8,
                border_width=1,
                border_color=accent,
            )
            card.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0 if col == 2 else 8))

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=14, pady=12)

            ctk.CTkLabel(
                inner,
                text=icon,
                font=ctk.CTkFont(size=22, weight="bold"),
                text_color=accent,
            ).pack(side="left", padx=(0, 12))

            txt = ctk.CTkFrame(inner, fg_color="transparent")
            txt.pack(side="left")

            ctk.CTkLabel(
                txt,
                text=label,
                font=ctk.CTkFont(size=11),
                text_color="#CBD5E1",
            ).pack(anchor="w")

            ctk.CTkLabel(
                txt,
                text=value,
                font=ctk.CTkFont(size=18, weight="bold"),
                text_color=accent,
            ).pack(anchor="w")

        # 2) Section Count Heading: Memory Modules (X Installed)
        ctk.CTkLabel(
            self.content,
            text=f"Memory Modules ({len(modules)} Installed)",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=12, pady=(4, 8))

        # 3) Individual Module Cards (Scrollable)
        if not modules:
            empty = ctk.CTkFrame(self.content, fg_color="#141820", corner_radius=10)
            empty.pack(fill="x", padx=10, pady=6)
            ctk.CTkLabel(
                empty,
                text="No DIMM module details returned by WMI on this system.",
                text_color="#94A3B8",
            ).pack(pady=18)
            return

        for m in modules:
            card = ctk.CTkFrame(
                self.content,
                fg_color="#141820",
                corner_radius=10,
                border_width=1,
                border_color="#2A3242",
            )
            card.pack(fill="x", padx=10, pady=7)

            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=16, pady=(14, 6))

            ctk.CTkLabel(
                head,
                text="▤",
                font=ctk.CTkFont(size=24, weight="bold"),
                text_color="#C084FC",
            ).pack(side="left", padx=(0, 12))

            head_right = ctk.CTkFrame(head, fg_color="transparent")
            head_right.pack(side="left", fill="x", expand=True)

            ctk.CTkLabel(
                head_right,
                text=f"Memory Module - {m.get('locator', 'DIMM')}",
                font=ctk.CTkFont(size=16, weight="bold"),
                text_color="#F8FAFC",
            ).pack(anchor="w")

            badges = ctk.CTkFrame(head_right, fg_color="transparent")
            badges.pack(anchor="w", pady=(5, 0))

            for b_text, b_bg in [
                (m.get("capacity_label", "N/A"), "#2563EB"),
                (m.get("type", "DDR"), "#7C3AED"),
                (m.get("speed", "N/A"), "#059669"),
            ]:
                ctk.CTkLabel(
                    badges,
                    text=b_text,
                    fg_color=b_bg,
                    text_color="#FFFFFF",
                    corner_radius=5,
                    font=ctk.CTkFont(size=11, weight="bold"),
                    padx=8,
                    pady=2,
                ).pack(side="left", padx=(0, 6))

            # 2-column detail grid
            grid = ctk.CTkFrame(card, fg_color="transparent")
            grid.pack(fill="x", padx=20, pady=(6, 16))
            grid.grid_columnconfigure(0, weight=1, uniform="col_l")
            grid.grid_columnconfigure(1, weight=1, uniform="col_r")

            left_fields = [
                ("Bank Label:", m.get("bank", "N/A")),
                ("Manufacturer:", m.get("manufacturer", "N/A")),
                ("Part Number:", m.get("part_number", "N/A")),
                ("Serial Number:", m.get("serial_number", "N/A")),
                ("Device Locator:", m.get("locator", "N/A")),
            ]
            right_fields = [
                ("Form Factor:", m.get("form_factor", "DIMM")),
                ("Data Width:", m.get("data_width", "64 bits")),
                ("Voltage:", m.get("voltage", "N/A")),
            ]

            for r_idx, (k, v) in enumerate(left_fields):
                row = ctk.CTkFrame(grid, fg_color="transparent")
                row.grid(row=r_idx, column=0, sticky="w", pady=2)
                ctk.CTkLabel(row, text=k, width=130, anchor="w", text_color="#94A3B8").pack(side="left")
                ctk.CTkLabel(row, text=str(v), anchor="w", text_color="#F1F5F9", font=ctk.CTkFont(weight="bold")).pack(side="left")

            for r_idx, (k, v) in enumerate(right_fields):
                row = ctk.CTkFrame(grid, fg_color="transparent")
                row.grid(row=r_idx, column=1, sticky="w", pady=2, padx=(24, 0))
                ctk.CTkLabel(row, text=k, width=130, anchor="w", text_color="#94A3B8").pack(side="left")
                ctk.CTkLabel(row, text=str(v), anchor="w", text_color="#F1F5F9", font=ctk.CTkFont(weight="bold")).pack(side="left")

    def _render_about_section(self) -> None:
        hero = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=10,
            border_width=1,
            border_color="#374151",
        )
        hero.pack(fill="x", padx=10, pady=(10, 12))

        hero_row = ctk.CTkFrame(hero, fg_color="transparent")
        hero_row.pack(fill="x", padx=20, pady=18)
        profile_picture = Path(__file__).resolve().parents[1] / "Image" / "tamim.png"
        profile_image_error = ""
        self.profile_image = None
        if profile_picture.is_file():
            try:
                self.profile_image = self._load_ctk_image(
                    profile_picture,
                    (88, 88),
                    centering=(0.5, 0.42),
                )
            except OSError as exc:
                profile_image_error = f"Profile photo could not be loaded: {exc}"
        else:
            profile_image_error = "Profile photo not found: Image/tamim.png"

        avatar = ctk.CTkLabel(
            hero_row,
            text="" if self.profile_image else "MT",
            image=self.profile_image,
            width=88,
            height=88,
            corner_radius=0,
            fg_color="transparent",
            text_color="#67E8F9",
            font=ctk.CTkFont(size=28, weight="bold"),
        )
        avatar.pack(side="left", padx=(0, 18))

        identity = ctk.CTkFrame(hero_row, fg_color="transparent")
        identity.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            identity,
            text="MD. Moniruzzaman Tamim",
            font=ctk.CTkFont(size=23, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            identity,
            text="Network Engineer  •  NOC Executive",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#22D3EE",
        ).pack(anchor="w", pady=(5, 2))
        if profile_image_error:
            ctk.CTkLabel(
                identity,
                text=profile_image_error,
                font=ctk.CTkFont(size=11),
                text_color="#FBBF24",
                wraplength=500,
            ).pack(anchor="w")

        self._render_app_overview()
        self._render_app_security_notes()
        self._render_windows_security_overview()

        bio_card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        bio_card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(
            bio_card,
            text="About",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            bio_card,
            text=(
                "Hi, I’m MD. Moniruzzaman Tamim, a Network Engineer "
                "with over 4 years of experience in ISP network operations and client support. "
                "Currently working at X-Press Technologies Limited, I manage core routers, "
                "switches, OLTs, and multi-POP routing (BGP, OSPF, VLANs, and CGNAT). "
                "Alongside networking, I am pursuing my B.Sc. in CSE at Canadian University "
                "of Bangladesh and enjoy building full-stack web tools and automation scripts "
                "to make everyday NOC tasks faster and smarter."
            ),
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 16))

        profile_card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        profile_card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(
            profile_card,
            text="Professional Details",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 8))

        profile_fields = [
            ("Experience", "4+ years"),
            ("Organization", "X-Press Technologies Limited"),
            ("Expertise", "ISP operations, routers, switches, OLTs, BGP, OSPF, VLANs, CGNAT"),
            ("Education", "B.Sc. in CSE — Canadian University of Bangladesh (in progress)"),
        ]
        for label, value in profile_fields:
            row = ctk.CTkFrame(profile_card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(
                row,
                text=f"{label}:",
                width=140,
                anchor="w",
                text_color="#94A3B8",
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=value,
                anchor="w",
                text_color="#F1F5F9",
                wraplength=650,
                justify="left",
            ).pack(side="left", fill="x", expand=True)
        ctk.CTkFrame(profile_card, height=10, fg_color="transparent").pack()

        links_card = ctk.CTkFrame(
            self.content,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        links_card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(
            links_card,
            text="Find Me Online",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=16, pady=(14, 8))
        links_grid = ctk.CTkFrame(links_card, fg_color="transparent")
        links_grid.pack(fill="x", padx=11)

        links = [
            ("GitHub", "github.com/MoniruzzamanTamim", "https://github.com/MoniruzzamanTamim", "⌘"),
            ("LinkedIn", "linkedin.com/in/moniruzzamantamim", "https://linkedin.com/in/moniruzzamantamim", "in"),
            ("X (Twitter)", "x.com/tamim0399", "https://x.com/tamim0399", "𝕏"),
            ("Facebook", "facebook.com/moniruzzamantamim99", "https://facebook.com/moniruzzamantamim99", "f"),
            ("Portfolio", "tamimnetwork.vercel.app", "https://tamimnetwork.vercel.app", "↗"),
        ]
        for index, (name, address, url, icon) in enumerate(links):
            column = index % 3
            row_index = index // 3
            link = ctk.CTkFrame(links_grid, fg_color="#20242D", corner_radius=7)
            link.grid(
                row=row_index,
                column=column,
                sticky="ew",
                padx=(16 if column == 0 else 5, 5),
                pady=5,
            )
            ctk.CTkButton(
                link,
                text=f"{icon}  {name}",
                anchor="w",
                fg_color="transparent",
                hover_color="#263248",
                text_color="#38BDF8",
                command=lambda target=url: webbrowser.open(target),
            ).pack(fill="x", padx=4, pady=(4, 0))
            ctk.CTkLabel(
                link,
                text=address,
                font=ctk.CTkFont(size=10),
                text_color="#94A3B8",
                wraplength=220,
            ).pack(anchor="w", padx=12, pady=(0, 8))
        links_grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="about_links")
        ctk.CTkFrame(links_card, height=8, fg_color="transparent").pack()

    def render_tab(self) -> None:
        self._clear_content()
        ov = self.data.get("overview", {})
        if not ov and self.active_tab not in ("Updates", "About"):
            return

        tab_meta = {
            "Dashboard": ("◈", "#38BDF8", "System Dashboard"),
            "CPU": ("▦", "#F87171", "Processor Information"),
            "RAM": ("▤", "#C084FC", "Memory Information"),
            "Screens": ("▣", "#22D3EE", "Screen Information"),
            "Network": ("⌁", "#38BDF8", "Network Information"),
            "Storage": ("⛁", "#34D399", "Storage Information"),
            "Storage Health": ("♥", "#22C55E", "Storage Health"),
            "Motherboard & BIOS": ("⚙", "#FBBF24", "Motherboard Information"),
            "Updates": ("⇧", "#4ADE80", "Software Updates"),
            "About": ("ⓘ", "#38BDF8", "About the Developer"),
        }
        icon, color, title_text = tab_meta.get(self.active_tab, ("▤", "#22D3EE", self.active_tab))
        self.header_icon.configure(text=icon, text_color=color)
        self.header_title.configure(text=title_text)

        if self.active_tab == "RAM":
            self._render_memory_section(ov, self.data.get("ram_modules", []))
        elif self.active_tab == "Screens":
            self._render_screens_section(
                self.data.get("displays", []),
                self.data.get("display_errors", []),
            )
        elif self.active_tab == "Dashboard":
            DashboardView(self.content, self.data).pack(fill="x", expand=True)
        elif self.active_tab == "Network":
            NetworkView(
                self.content,
                self.data.get("network_adapters", []),
                self.data.get("network_errors", []),
            ).pack(fill="x", expand=True)
        elif self.active_tab == "CPU":
            self._render_cpu_section(ov, self.data.get("cpu_details", {}))
        elif self.active_tab == "Storage":
            self._render_storage_section(
                self.data.get("disks", []),
                self.data.get("logical_drives", []),
            )
        elif self.active_tab == "Storage Health":
            self._render_storage_health_section(
                self.data.get("disks", []),
                self.data.get("logical_drives", []),
            )
        elif self.active_tab == "About":
            self._render_about_section()
        elif self.active_tab == "Updates":
            self._render_updates_section()
        elif self.active_tab == "Motherboard & BIOS":
            self._render_motherboard_section(
                self.data.get("motherboard", {}),
                self.data.get("bios", {}),
                self.data.get("chassis", {}),
                self.data.get("system_slots", []),
                self.data.get("ram_modules", []),
            )

    def export_json(self) -> None:
        out_path = Path("system_info_report.json")
        out_path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        self.status_label.configure(text=f"Saved: {out_path.name}")
