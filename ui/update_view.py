import customtkinter as ctk

from ui.updater import APP_VERSION, ReleaseInfo, is_newer_version


class UpdateView(ctk.CTkFrame):
    def __init__(self, master, on_check, on_install, on_open_release, is_frozen):
        super().__init__(master, fg_color="transparent")
        self.on_check = on_check
        self.on_install = on_install
        self.on_open_release = on_open_release
        self.is_frozen = is_frozen

        card = ctk.CTkFrame(self, corner_radius=14)
        card.pack(fill="x", padx=20, pady=20)

        ctk.CTkLabel(
            card,
            text="Software Updates",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(anchor="w", padx=22, pady=(20, 6))
        ctk.CTkLabel(
            card,
            text=f"Installed version: v{APP_VERSION}",
            font=ctk.CTkFont(size=14),
        ).pack(anchor="w", padx=22, pady=(0, 12))

        self.status_label = ctk.CTkLabel(
            card,
            text="Checking for updates...",
            font=ctk.CTkFont(size=14),
            justify="left",
            wraplength=680,
        )
        self.status_label.pack(anchor="w", padx=22, pady=(0, 16))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(anchor="w", padx=18, pady=(0, 20))
        self.check_button = ctk.CTkButton(
            actions,
            text="Check for updates",
            command=self.on_check,
            width=150,
        )
        self.check_button.pack(side="left", padx=4)
        self.install_button = ctk.CTkButton(
            actions,
            text="Download and restart",
            command=self.on_install,
            width=170,
            state="disabled",
        )
        self.install_button.pack(side="left", padx=4)
        self.release_button = ctk.CTkButton(
            actions,
            text="Open release page",
            command=self.on_open_release,
            width=150,
            state="disabled",
        )
        self.release_button.pack(side="left", padx=4)

    def set_checking(self) -> None:
        self.status_label.configure(text="Checking GitHub for the latest stable release...")
        self.check_button.configure(state="disabled")
        self.install_button.configure(state="disabled")

    def set_error(self, message: str) -> None:
        self.status_label.configure(text=f"Update check failed: {message}")
        self.check_button.configure(state="normal")
        self.install_button.configure(state="disabled")

    def set_idle(self, message: str = "Select Check for updates to check GitHub Releases.") -> None:
        self.status_label.configure(text=message)
        self.check_button.configure(state="normal")
        self.install_button.configure(state="disabled")
        self.release_button.configure(state="disabled")

    def set_release(
        self,
        release: ReleaseInfo,
        is_installing: bool = False,
        error: str | None = None,
    ) -> None:
        self.release_button.configure(state="normal")
        if is_newer_version(release.version):
            message = f"Version {release.tag} is available."
            if not self.is_frozen:
                message += " Run the packaged CPUZX-PY.exe to install it."
            elif is_installing:
                message += " Downloading and verifying the update..."
            else:
                message += " The app will verify the download before replacing itself."
            if error:
                message += f"\nUpdate issue: {error}"
            self.status_label.configure(text=message)
            self.install_button.configure(
                state="disabled" if (not self.is_frozen or is_installing) else "normal"
            )
        else:
            message = f"You are using the latest version ({release.tag})."
            if error:
                message += f"\nUpdate check issue: {error}"
            self.status_label.configure(text=message)
            self.install_button.configure(state="disabled")
        self.check_button.configure(state="disabled" if is_installing else "normal")

    def set_installing(self, release: ReleaseInfo) -> None:
        self.status_label.configure(
            text=f"Downloading and verifying {release.tag}. The app will restart when ready..."
        )
        self.check_button.configure(state="disabled")
        self.install_button.configure(state="disabled")
        self.release_button.configure(state="disabled")
