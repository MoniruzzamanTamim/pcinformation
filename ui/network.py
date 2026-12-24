from __future__ import annotations

from typing import Any

import customtkinter as ctk


class NetworkView(ctk.CTkFrame):
    def __init__(
        self,
        master,
        adapters: list[dict[str, Any]],
        errors: list[str],
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self.adapters = adapters
        self.errors = errors
        self._build()

    def _build(self) -> None:
        connected = [
            adapter
            for adapter in self.adapters
            if adapter.get("status") == "Connected"
            or (adapter.get("status") == "Unknown" and adapter.get("addresses"))
        ]
        self._summary_card(
            [
                ("Connected adapters", str(len(connected)), "#22D3EE"),
                (
                    "LAN / Ethernet",
                    str(sum(adapter.get("kind") == "Ethernet" for adapter in self.adapters)),
                    "#34D399",
                ),
                (
                    "Wi-Fi",
                    str(sum(adapter.get("kind") == "Wi-Fi" for adapter in self.adapters)),
                    "#A78BFA",
                ),
            ]
        )

        ctk.CTkLabel(
            self,
            text="Network adapter details",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=10, pady=(4, 8))

        if not self.adapters:
            self._message_card("No network adapters with IP configuration were found.")

        for adapter in self.adapters:
            self._adapter_card(adapter)

        ctk.CTkLabel(
            self,
            text=(
                "Private/public labels apply to IP addresses assigned to this computer. "
                "An external public WAN IP lookup is not performed."
            ),
            text_color="#94A3B8",
            font=ctk.CTkFont(size=11),
            wraplength=840,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(4, 10))

        for error in self.errors:
            self._message_card(error, accent="#FBBF24")

    def _summary_card(self, items: list[tuple[str, str, str]]) -> None:
        card = ctk.CTkFrame(
            self,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        card.pack(fill="x", padx=10, pady=(10, 14))
        card.grid_columnconfigure((0, 1, 2), weight=1, uniform="network_summary")

        for column, (label, value, color) in enumerate(items):
            tile = ctk.CTkFrame(card, fg_color="transparent")
            tile.grid(row=0, column=column, sticky="ew", padx=10, pady=14)
            ctk.CTkLabel(
                tile,
                text=label,
                text_color="#94A3B8",
                font=ctk.CTkFont(size=12),
            ).pack(anchor="center")
            ctk.CTkLabel(
                tile,
                text=value,
                text_color=color,
                font=ctk.CTkFont(size=22, weight="bold"),
            ).pack(anchor="center", pady=(3, 0))

    def _adapter_card(self, adapter: dict[str, Any]) -> None:
        card = ctk.CTkFrame(
            self,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        card.pack(fill="x", padx=10, pady=(0, 10))

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(
            header,
            text=str(adapter.get("name", "Network adapter")),
            text_color="#F8FAFC",
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            header,
            text=str(adapter.get("kind", "Other")),
            fg_color="#1E293B",
            text_color="#22D3EE",
            corner_radius=5,
            padx=8,
            pady=3,
        ).pack(side="left", padx=8)
        status = str(adapter.get("status", "Unknown"))
        ctk.CTkLabel(
            header,
            text=status,
            fg_color="#14532D" if status == "Connected" else "#3F3F46",
            text_color="#86EFAC" if status == "Connected" else "#D4D4D8",
            corner_radius=5,
            padx=8,
            pady=3,
        ).pack(side="right")

        description = str(adapter.get("description", ""))
        if description and description != adapter.get("name"):
            ctk.CTkLabel(
                card,
                text=description,
                text_color="#94A3B8",
                font=ctk.CTkFont(size=11),
                anchor="w",
            ).pack(anchor="w", padx=14, pady=(0, 6))

        addresses = adapter.get("addresses", [])
        ip_text = "\n".join(
            f"{item.get('ip', 'N/A')}  ({item.get('scope', 'Unknown')}, IPv{item.get('version', '?')})"
            for item in addresses
        ) or "N/A"
        subnet_text = "\n".join(str(item.get("subnet", "N/A")) for item in addresses) or "N/A"
        gateway_text = "\n".join(str(gateway) for gateway in adapter.get("gateways", [])) or "N/A"
        fields = [
            ("IP address", ip_text),
            ("Subnet", subnet_text),
            ("Gateway", gateway_text),
            ("MAC address", str(adapter.get("mac_address", "N/A"))),
            ("Physical adapter", "Yes" if adapter.get("physical") else "No / virtual"),
        ]
        details = ctk.CTkFrame(card, fg_color="transparent")
        details.pack(fill="x", padx=14, pady=(4, 12))
        details.grid_columnconfigure((0, 1), weight=1, uniform="network_details")

        for index, (label, value) in enumerate(fields):
            column = index % 2
            row_index = index // 2
            row = ctk.CTkFrame(details, fg_color="transparent")
            row.grid(row=row_index, column=column, sticky="nw", padx=(0, 12), pady=4)
            ctk.CTkLabel(
                row,
                text=f"{label}:",
                width=110,
                anchor="nw",
                text_color="#94A3B8",
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=value,
                anchor="nw",
                justify="left",
                wraplength=280,
                text_color="#F1F5F9",
            ).pack(side="left", fill="x", expand=True)

    def _message_card(self, message: str, accent: str = "#94A3B8") -> None:
        card = ctk.CTkFrame(
            self,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        card.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            card,
            text=message,
            text_color=accent,
            anchor="w",
            justify="left",
            wraplength=840,
        ).pack(fill="x", padx=14, pady=10)
