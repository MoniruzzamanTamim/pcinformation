import customtkinter as ctk

from collectors.security_info import WindowsSecurityStatus


def _enabled_text(value: bool | None) -> str:
    if value is True:
        return "On"
    if value is False:
        return "Off"
    return "Unknown"


class SecurityOverviewView(ctk.CTkFrame):
    def __init__(self, master, on_refresh) -> None:
        super().__init__(
            master,
            fg_color="#141820",
            corner_radius=8,
            border_width=1,
            border_color="#374151",
        )
        self.on_refresh = on_refresh

        heading = ctk.CTkFrame(self, fg_color="transparent")
        heading.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            heading,
            text="Windows Security Snapshot",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#F8FAFC",
        ).pack(side="left")
        self.refresh_button = ctk.CTkButton(
            heading,
            text="Refresh checks",
            width=112,
            height=28,
            command=self.on_refresh,
        )
        self.refresh_button.pack(side="right")

        self.assessment_label = ctk.CTkLabel(
            self,
            text="Checking Windows security settings...",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#FBBF24",
            anchor="w",
            wraplength=760,
            justify="left",
        )
        self.assessment_label.pack(fill="x", padx=16, pady=(6, 8))

        self.rows_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.rows_frame.pack(fill="x", padx=16)
        self.errors_label = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(size=10),
            text_color="#FBBF24",
            anchor="w",
            wraplength=760,
            justify="left",
        )
        self.errors_label.pack(fill="x", padx=16, pady=(6, 4))
        ctk.CTkLabel(
            self,
            text=(
                "Checks are limited to Defender, registered antivirus, firewall profiles, "
                "and Secure Boot. Unknown results are not treated as safe."
            ),
            font=ctk.CTkFont(size=10),
            text_color="#94A3B8",
            anchor="w",
            wraplength=760,
            justify="left",
        ).pack(fill="x", padx=16, pady=(0, 14))

    def set_checking(self) -> None:
        self.assessment_label.configure(
            text="Checking Windows security settings...",
            text_color="#FBBF24",
        )
        self.refresh_button.configure(state="disabled")
        self.errors_label.configure(text="")

    def set_result(self, status: WindowsSecurityStatus) -> None:
        assessment_color = "#4ADE80"
        if status.assessment.startswith("Attention:"):
            assessment_color = "#F87171"
        elif status.assessment.startswith(("Review:", "Incomplete:")):
            assessment_color = "#FBBF24"
        self.assessment_label.configure(
            text=status.assessment,
            text_color=assessment_color,
        )

        for row in self.rows_frame.winfo_children():
            row.destroy()

        antivirus_text = (
            ", ".join(status.registered_antivirus)
            if status.registered_antivirus
            else (
                "None reported"
                if status.antivirus_inventory_available
                else "Unknown"
            )
        )
        rows = [
            ("Microsoft Defender Antivirus", _enabled_text(status.defender_enabled)),
            (
                "Real-time protection",
                _enabled_text(status.real_time_protection_enabled),
            ),
            ("Registered antivirus", antivirus_text),
        ]
        if status.firewall_profiles:
            rows.extend(
                (
                    f"{profile.name} firewall",
                    _enabled_text(profile.enabled),
                )
                for profile in status.firewall_profiles
            )
        else:
            rows.append(("Windows Firewall", "Unknown"))
        rows.append(("Secure Boot", _enabled_text(status.secure_boot_enabled)))

        for name, value in rows:
            row = ctk.CTkFrame(self.rows_frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(
                row,
                text=name,
                anchor="w",
                text_color="#CBD5E1",
                width=230,
            ).pack(side="left")
            value_color = "#4ADE80" if value == "On" else "#E2E8F0"
            if value == "Off":
                value_color = "#F87171"
            elif value == "Unknown":
                value_color = "#FBBF24"
            ctk.CTkLabel(
                row,
                text=value,
                anchor="w",
                text_color=value_color,
                wraplength=500,
                justify="left",
            ).pack(side="left", fill="x", expand=True)

        self.errors_label.configure(
            text="; ".join(status.errors) if status.errors else ""
        )
        self.refresh_button.configure(state="normal")

    def set_error(self, message: str) -> None:
        self.assessment_label.configure(
            text="Security checks could not be completed.",
            text_color="#FBBF24",
        )
        self.errors_label.configure(text=message)
        self.refresh_button.configure(state="normal")
