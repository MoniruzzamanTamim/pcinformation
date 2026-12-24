from __future__ import annotations

import time
import tkinter as tk
from typing import Any

import customtkinter as ctk
import psutil


class DashboardView(ctk.CTkFrame):
    _history_limit = 60
    _poll_interval_ms = 1000

    def __init__(self, master, system_data: dict[str, Any]) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self.system_data = system_data
        self._history: dict[str, list[float]] = {"cpu": [], "memory": []}
        self._network_sample: tuple[float, str, int, int] | None = None
        self._chart_canvases: dict[str, tk.Canvas] = {}
        self._chart_values: dict[str, ctk.CTkLabel] = {}
        self._metric_values: dict[str, ctk.CTkLabel] = {}
        self._metric_details: dict[str, ctk.CTkLabel] = {}
        self._metric_bars: dict[str, ctk.CTkProgressBar] = {}
        self._process_rows: list[dict[str, Any]] = []
        self._storage_rows: list[dict[str, Any]] = []
        self._poll_job: str | None = None

        self._build_layout()
        self._update_metrics(self._sample_metrics())
        self._poll_job = self.after(self._poll_interval_ms, self._poll)

    def destroy(self) -> None:
        if self._poll_job is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        super().destroy()

    def _build_layout(self) -> None:
        self._build_system_header()
        self._build_metric_cards()
        self._build_history_charts()
        self._build_storage_and_network()
        self._build_process_table()

    def _build_system_header(self) -> None:
        overview = self.system_data.get("overview", {})
        header = ctk.CTkFrame(
            self,
            fg_color="#20242D",
            corner_radius=4,
            border_width=1,
            border_color="#50545C",
        )
        header.pack(fill="x", pady=(0, 10))

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=14, pady=12)
        ctk.CTkLabel(
            left,
            text="▣",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color="#3B82F6",
        ).pack(side="left", padx=(0, 10))

        identity = ctk.CTkFrame(left, fg_color="transparent")
        identity.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            identity,
            text=str(overview.get("hostname", "PC")).upper(),
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w")
        ctk.CTkLabel(
            identity,
            text=str(overview.get("cpu_name", "Hardware Monitor")),
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
        ).pack(anchor="w", pady=(2, 0))

        status = ctk.CTkFrame(header, fg_color="transparent")
        status.pack(side="right", padx=14, pady=10)
        self._online_label = ctk.CTkLabel(
            status,
            text="● Checking network",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#22C55E",
        )
        self._online_label.pack(anchor="e", pady=(0, 5))
        architecture = "64-bit" if "64" in str(overview.get("arch", "")).lower() else "32-bit"
        self._system_details_label = ctk.CTkLabel(
            status,
            text=(
                f"{overview.get('os_short', 'Windows')}  •  {architecture}\n"
                f"Uptime: {overview.get('uptime', 'N/A')}  •  Processes: --"
            ),
            font=ctk.CTkFont(size=10),
            text_color="#CBD5E1",
            justify="right",
        )
        self._system_details_label.pack(anchor="e")

    def _build_metric_cards(self) -> None:
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", pady=(0, 10))
        cards.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="dashboard_metric")
        definitions = (
            ("cpu", "CPU", "▦", "#3B82F6", "#1A2B43"),
            ("memory", "Memory", "◉", "#A855F7", "#2B1F3E"),
            ("disk", "Disk", "▤", "#F59E0B", "#382A12"),
            ("network", "Network", "◎", "#22C55E", "#163526"),
        )
        for column, (key, title, icon, accent, background) in enumerate(definitions):
            card = ctk.CTkFrame(
                cards,
                fg_color=background,
                corner_radius=4,
                border_width=1,
                border_color="#50545C",
            )
            card.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=(0 if column == 0 else 5, 0 if column == 3 else 5),
            )
            title_row = ctk.CTkFrame(card, fg_color="transparent")
            title_row.pack(fill="x", padx=8, pady=(8, 3))
            ctk.CTkLabel(
                title_row,
                text=icon,
                width=25,
                height=25,
                fg_color="#20242D",
                text_color=accent,
                font=ctk.CTkFont(size=15, weight="bold"),
                corner_radius=3,
            ).pack(side="left", padx=(0, 7))
            ctk.CTkLabel(
                title_row,
                text=title,
                font=ctk.CTkFont(size=11),
                text_color="#CBD5E1",
            ).pack(side="left")

            value = ctk.CTkLabel(
                card,
                text="--",
                font=ctk.CTkFont(size=21, weight="bold"),
                text_color=accent,
            )
            value.pack(anchor="w", padx=10, pady=(1, 0))
            detail = ctk.CTkLabel(
                card,
                text="",
                font=ctk.CTkFont(size=9),
                text_color="#CBD5E1",
            )
            detail.pack(anchor="w", padx=10, pady=(0, 7))
            progress = ctk.CTkProgressBar(
                card,
                height=7,
                progress_color=accent,
                fg_color="#454545",
                corner_radius=0,
            )
            progress.set(0)
            progress.pack(fill="x", padx=8, pady=(0, 8))
            self._metric_values[key] = value
            self._metric_details[key] = detail
            self._metric_bars[key] = progress

    def _build_history_charts(self) -> None:
        charts = ctk.CTkFrame(self, fg_color="transparent")
        charts.pack(fill="x", pady=(0, 10))
        charts.grid_columnconfigure((0, 1), weight=1, uniform="dashboard_chart")

        for column, (key, title, color) in enumerate(
            (("cpu", "CPU Usage History", "#3B82F6"), ("memory", "Memory Usage History", "#A855F7"))
        ):
            panel = ctk.CTkFrame(
                charts,
                fg_color="#202020",
                corner_radius=3,
                border_width=1,
                border_color="#505050",
            )
            panel.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=(0 if column == 0 else 5, 0 if column == 1 else 5),
            )
            title_row = ctk.CTkFrame(panel, fg_color="transparent")
            title_row.pack(fill="x", padx=9, pady=(7, 0))
            ctk.CTkLabel(
                title_row,
                text=f"▤  {title}",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color="#F8FAFC",
            ).pack(side="left")
            current_value = ctk.CTkLabel(
                title_row,
                text="0.0%",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=color,
            )
            current_value.pack(side="right")
            chart = tk.Canvas(
                panel,
                height=145,
                bg="#202020",
                highlightthickness=0,
                borderwidth=0,
            )
            chart.pack(fill="both", expand=True, padx=3, pady=(4, 5))
            chart.bind(
                "<Configure>",
                lambda event, name=key: self._draw_chart(name, event.width, event.height),
            )
            self._chart_canvases[key] = chart
            self._chart_values[key] = current_value

    def _build_storage_and_network(self) -> None:
        panels = ctk.CTkFrame(self, fg_color="transparent")
        panels.pack(fill="x", pady=(0, 10))
        panels.grid_columnconfigure((0, 1), weight=1, uniform="dashboard_bottom")

        storage = ctk.CTkFrame(
            panels,
            fg_color="#202020",
            corner_radius=3,
            border_width=1,
            border_color="#505050",
        )
        storage.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        ctk.CTkLabel(
            storage,
            text="▤  Storage Overview",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=9, pady=(7, 6))

        drives = self.system_data.get("logical_drives", [])
        if not drives:
            ctk.CTkLabel(
                storage,
                text="No logical drive information available.",
                text_color="#94A3B8",
            ).pack(anchor="w", padx=10, pady=12)
        for drive in drives[:6]:
            row = ctk.CTkFrame(storage, fg_color="transparent")
            row.pack(fill="x", padx=8, pady=3)
            ctk.CTkLabel(
                row,
                text=drive.get("drive", "?"),
                width=28,
                height=22,
                fg_color="#2563EB",
                text_color="#FFFFFF",
                corner_radius=2,
                font=ctk.CTkFont(size=10, weight="bold"),
            ).pack(side="left", padx=(0, 6))
            details = ctk.CTkFrame(row, fg_color="transparent")
            details.pack(side="left", fill="x", expand=True)
            text_row = ctk.CTkFrame(details, fg_color="transparent")
            text_row.pack(fill="x")
            ctk.CTkLabel(
                text_row,
                text=drive.get("name", "Local Disk"),
                font=ctk.CTkFont(size=10),
                text_color="#E2E8F0",
            ).pack(side="left")
            ctk.CTkLabel(
                text_row,
                text=f"{float(drive.get('free_gb', 0) or 0):.1f} GB free",
                font=ctk.CTkFont(size=9),
                text_color="#CBD5E1",
            ).pack(side="right")
            percent = float(drive.get("used_pct", 0) or 0)
            bar = ctk.CTkProgressBar(
                details,
                height=5,
                progress_color="#F59E0B" if percent >= 80 else "#22C55E",
                fg_color="#454545",
                corner_radius=0,
            )
            bar.set(min(max(percent / 100, 0), 1))
            bar.pack(fill="x", pady=(3, 0))
            self._storage_rows.append({"drive": drive.get("drive", "?"), "bar": bar})

        network = ctk.CTkFrame(
            panels,
            fg_color="#202020",
            corner_radius=3,
            border_width=1,
            border_color="#505050",
        )
        network.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        ctk.CTkLabel(
            network,
            text="●  Network Activity",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=9, pady=(7, 8))
        self._network_labels: dict[str, ctk.CTkLabel] = {}
        for key, title, color in (
            ("download", "↓  Download", "#22C55E"),
            ("upload", "↑  Upload", "#3B82F6"),
        ):
            row = ctk.CTkFrame(network, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=4)
            ctk.CTkLabel(
                row,
                text=title,
                font=ctk.CTkFont(size=11),
                text_color="#CBD5E1",
            ).pack(side="left")
            label = ctk.CTkLabel(
                row,
                text="0 B/s",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=color,
            )
            label.pack(side="left", padx=(14, 0))
            self._network_labels[key] = label
        self._network_labels["adapter"] = ctk.CTkLabel(
            network,
            text="Adapter: checking...",
            font=ctk.CTkFont(size=9),
            text_color="#94A3B8",
            anchor="w",
        )
        self._network_labels["adapter"].pack(fill="x", padx=10, pady=(8, 9))

    def _build_process_table(self) -> None:
        panel = ctk.CTkFrame(
            self,
            fg_color="#202020",
            corner_radius=3,
            border_width=1,
            border_color="#505050",
        )
        panel.pack(fill="x", pady=(0, 10))
        title_row = ctk.CTkFrame(panel, fg_color="transparent")
        title_row.pack(fill="x", padx=9, pady=(7, 5))
        ctk.CTkLabel(
            title_row,
            text="▤  Top Processes",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F8FAFC",
        ).pack(side="left")
        self._process_count_label = ctk.CTkLabel(
            title_row,
            text="Processes: --",
            font=ctk.CTkFont(size=10),
            text_color="#94A3B8",
        )
        self._process_count_label.pack(side="right")

        table = ctk.CTkFrame(panel, fg_color="transparent")
        table.pack(fill="x", padx=4, pady=(0, 5))
        table.grid_columnconfigure(0, weight=3, uniform="process_name")
        table.grid_columnconfigure(1, weight=1, uniform="process_pid")
        table.grid_columnconfigure(2, weight=3, uniform="process_cpu")
        table.grid_columnconfigure(3, weight=2, uniform="process_memory")
        table.grid_columnconfigure(4, weight=1, uniform="process_status")
        for column, label in enumerate(("Name", "PID", "CPU %", "Memory", "Status")):
            ctk.CTkLabel(
                table,
                text=label,
                anchor="w",
                font=ctk.CTkFont(size=10, weight="bold"),
                text_color="#CBD5E1",
            ).grid(row=0, column=column, sticky="ew", padx=7, pady=(3, 6))

        for row_index in range(8):
            background = "#292929" if row_index % 2 else "#202020"
            row = ctk.CTkFrame(table, fg_color=background, corner_radius=0)
            row.grid(row=row_index + 1, column=0, columnspan=5, sticky="ew")
            row.grid_columnconfigure(0, weight=3, uniform="process_name")
            row.grid_columnconfigure(1, weight=1, uniform="process_pid")
            row.grid_columnconfigure(2, weight=3, uniform="process_cpu")
            row.grid_columnconfigure(3, weight=2, uniform="process_memory")
            row.grid_columnconfigure(4, weight=1, uniform="process_status")
            values = {}
            for column, key in ((0, "name"), (1, "pid"), (3, "memory"), (4, "status")):
                label = ctk.CTkLabel(
                    row,
                    text="--",
                    anchor="w",
                    font=ctk.CTkFont(size=10),
                    text_color="#E2E8F0",
                )
                label.grid(row=0, column=column, sticky="ew", padx=7, pady=5)
                values[key] = label

            cpu_cell = ctk.CTkFrame(row, fg_color="transparent")
            cpu_cell.grid(row=0, column=2, sticky="ew", padx=7, pady=5)
            cpu_cell.grid_columnconfigure(1, weight=1)
            cpu_label = ctk.CTkLabel(
                cpu_cell,
                text="0.0%",
                width=42,
                anchor="w",
                font=ctk.CTkFont(size=9),
                text_color="#3B82F6",
            )
            cpu_label.grid(row=0, column=0, sticky="w", padx=(0, 5))
            cpu_bar = ctk.CTkProgressBar(
                cpu_cell,
                height=6,
                progress_color="#3B82F6",
                fg_color="#454545",
                corner_radius=0,
            )
            cpu_bar.set(0)
            cpu_bar.grid(row=0, column=1, sticky="ew")
            values["cpu"] = cpu_label
            values["cpu_bar"] = cpu_bar
            self._process_rows.append(values)

    def _sample_metrics(self) -> dict[str, Any]:
        overview = self.system_data.get("overview", {})
        memory = psutil.virtual_memory()
        drives = self.system_data.get("logical_drives", [])
        system_drive = next(
            (
                drive
                for drive in drives
                if str(drive.get("drive", "")).upper().startswith("C:")
            ),
            drives[0] if drives else {},
        )
        try:
            disk_percent = float(system_drive.get("used_pct", 0) or 0)
            disk_free_gb = float(system_drive.get("free_gb", 0) or 0)
        except (TypeError, ValueError):
            disk_percent = 0.0
            disk_free_gb = 0.0

        network_name = ""
        download_rate = 0.0
        upload_rate = 0.0
        now = time.monotonic()
        counters = psutil.net_io_counters(pernic=True) or {}
        interface_stats = psutil.net_if_stats()
        active_interfaces = [
            name
            for name, stats in interface_stats.items()
            if stats.isup and name in counters and name.casefold() not in ("lo", "loopback")
        ]
        if active_interfaces:
            network_name = max(
                active_interfaces,
                key=lambda name: counters[name].bytes_recv + counters[name].bytes_sent,
            )
            current = counters[network_name]
            if self._network_sample is not None:
                previous_time, previous_name, previous_recv, previous_sent = self._network_sample
                elapsed = now - previous_time
                if previous_name == network_name and elapsed > 0:
                    download_rate = max(0, current.bytes_recv - previous_recv) / elapsed
                    upload_rate = max(0, current.bytes_sent - previous_sent) / elapsed
            self._network_sample = (now, network_name, current.bytes_recv, current.bytes_sent)
        else:
            self._network_sample = None

        processes = []
        for process in psutil.process_iter(["pid", "name"]):
            try:
                process_info = process.info
                processes.append(
                    {
                        "name": process_info.get("name") or "Unknown",
                        "pid": process_info.get("pid", 0),
                        "cpu_percent": max(0.0, process.cpu_percent(interval=None)),
                        "memory_bytes": process.memory_info().rss,
                        "status": process.status().title(),
                    }
                )
            except psutil.Error:
                continue
        processes.sort(
            key=lambda process: (process["cpu_percent"], process["memory_bytes"]),
            reverse=True,
        )

        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": memory.percent,
            "memory_used_gb": memory.used / (1024**3),
            "memory_total_gb": memory.total / (1024**3),
            "disk_percent": disk_percent,
            "disk_free_gb": disk_free_gb,
            "disk_name": system_drive.get("drive", "Disk"),
            "network_name": network_name,
            "download_rate": download_rate,
            "upload_rate": upload_rate,
            "process_count": len(psutil.pids()),
            "processes": processes[:8],
            "uptime": overview.get("uptime", "N/A"),
        }

    @staticmethod
    def _format_rate(bytes_per_second: float) -> str:
        if bytes_per_second >= 1024**2:
            return f"{bytes_per_second / (1024**2):.1f} MB/s"
        if bytes_per_second >= 1024:
            return f"{bytes_per_second / 1024:.1f} KB/s"
        return f"{bytes_per_second:.0f} B/s"

    def _poll(self) -> None:
        self._poll_job = None
        if not self.winfo_exists():
            return
        self._update_metrics(self._sample_metrics())
        self._poll_job = self.after(self._poll_interval_ms, self._poll)

    def _update_metrics(self, metrics: dict[str, Any]) -> None:
        self._history["cpu"].append(float(metrics["cpu_percent"]))
        self._history["memory"].append(float(metrics["memory_percent"]))
        for history in self._history.values():
            del history[:-self._history_limit]

        cpu = float(metrics["cpu_percent"])
        memory = float(metrics["memory_percent"])
        disk = float(metrics["disk_percent"])
        network_active = bool(metrics["network_name"])
        self._metric_values["cpu"].configure(text=f"{cpu:.1f}%")
        self._metric_details["cpu"].configure(
            text=str(self.system_data.get("overview", {}).get("cpu_name", "Processor"))[:36]
        )
        self._metric_bars["cpu"].set(min(max(cpu / 100, 0), 1))

        self._metric_values["memory"].configure(text=f"{memory:.1f}%")
        self._metric_details["memory"].configure(
            text=f"{metrics['memory_used_gb']:.2f} GB / {metrics['memory_total_gb']:.2f} GB"
        )
        self._metric_bars["memory"].set(min(max(memory / 100, 0), 1))

        self._metric_values["disk"].configure(text=f"{disk:.1f}%")
        self._metric_details["disk"].configure(
            text=f"{metrics['disk_free_gb']:.2f} GB free  •  {metrics['disk_name']}"
        )
        self._metric_bars["disk"].set(min(max(disk / 100, 0), 1))

        self._metric_values["network"].configure(text="Active" if network_active else "Offline")
        self._metric_details["network"].configure(
            text=metrics["network_name"] or "No active adapter"
        )
        self._metric_bars["network"].set(1 if network_active else 0)

        self._online_label.configure(
            text="● Online" if network_active else "● Offline",
            text_color="#22C55E" if network_active else "#EF4444",
        )
        self._system_details_label.configure(
            text=(
                f"{self.system_data.get('overview', {}).get('os_short', 'Windows')}  •  "
                f"{'64-bit' if '64' in str(self.system_data.get('overview', {}).get('arch', '')).lower() else '32-bit'}\n"
                f"Uptime: {metrics['uptime']}  •  Processes: {metrics['process_count']}"
            )
        )
        self._process_count_label.configure(text=f"Processes: {metrics['process_count']}")
        self._network_labels["download"].configure(text=self._format_rate(metrics["download_rate"]))
        self._network_labels["upload"].configure(text=self._format_rate(metrics["upload_rate"]))
        self._network_labels["adapter"].configure(
            text=f"Adapter: {metrics['network_name'] or 'N/A'}"
        )
        self._update_process_rows(metrics["processes"])

        for key in ("cpu", "memory"):
            self._chart_values[key].configure(
                text=f"{self._history[key][-1]:.1f}%"
            )
            self._draw_chart(key)

    def _update_process_rows(self, processes: list[dict[str, Any]]) -> None:
        for index, row in enumerate(self._process_rows):
            if index >= len(processes):
                row["name"].configure(text="--")
                row["pid"].configure(text="--")
                row["cpu"].configure(text="0.0%")
                row["cpu_bar"].set(0)
                row["memory"].configure(text="--")
                row["status"].configure(text="--")
                continue

            process = processes[index]
            cpu = min(float(process["cpu_percent"]), 100)
            row["name"].configure(text=str(process["name"])[:28])
            row["pid"].configure(text=str(process["pid"]))
            row["cpu"].configure(text=f"{cpu:.1f}%")
            row["cpu_bar"].set(cpu / 100)
            row["memory"].configure(text=f"{process['memory_bytes'] / (1024**2):.1f} MB")
            row["status"].configure(text=process["status"])

    def _draw_chart(
        self, key: str, width: int | None = None, height: int | None = None
    ) -> None:
        canvas = self._chart_canvases[key]
        width = width if width is not None else canvas.winfo_width()
        height = height if height is not None else canvas.winfo_height()
        values = self._history[key]
        if width <= 2 or height <= 2:
            return

        canvas.delete("all")
        padding = 12
        for fraction in (0.25, 0.5, 0.75):
            y = padding + (height - padding * 2) * fraction
            canvas.create_line(0, y, width, y, fill="#414141", width=1)
        if not values:
            return

        points = []
        chart_width = max(1, width - padding * 2)
        chart_height = max(1, height - padding * 2)
        for index, value in enumerate(values):
            x = padding + chart_width * index / max(1, self._history_limit - 1)
            y = height - padding - chart_height * min(max(value, 0), 100) / 100
            points.extend((x, y))

        color = "#3B82F6" if key == "cpu" else "#A855F7"
        fill = "#263A5B" if key == "cpu" else "#3A2B50"
        polygon = [padding, height - padding, *points, points[-2], height - padding]
        canvas.create_polygon(*polygon, fill=fill, outline="")
        if len(points) >= 4:
            canvas.create_line(*points, fill=color, width=2, smooth=True)
        else:
            x, y = points
            canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline=color)
