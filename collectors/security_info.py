from __future__ import annotations

from dataclasses import dataclass
import json
import os
import subprocess
from typing import Any


@dataclass(frozen=True)
class FirewallProfile:
    name: str
    enabled: bool | None


@dataclass(frozen=True)
class WindowsSecurityStatus:
    defender_enabled: bool | None
    real_time_protection_enabled: bool | None
    antivirus_inventory_available: bool
    registered_antivirus: tuple[str, ...]
    firewall_profiles: tuple[FirewallProfile, ...]
    secure_boot_enabled: bool | None
    errors: tuple[str, ...] = ()

    @property
    def assessment(self) -> str:
        if any(profile.enabled is False for profile in self.firewall_profiles):
            return "Attention: one or more Windows Firewall profiles are off."

        defender_off = (
            self.defender_enabled is False
            or self.real_time_protection_enabled is False
        )
        if defender_off and self.antivirus_inventory_available and not self.registered_antivirus:
            return "Attention: no active antivirus protection was confirmed."
        if defender_off and self.registered_antivirus:
            return "Review: another antivirus is registered; its active status is unverified."
        if self.secure_boot_enabled is False:
            return "Review: Secure Boot is off."

        expected_profiles = {"domain", "private", "public"}
        available_profiles = {
            profile.name.casefold()
            for profile in self.firewall_profiles
            if profile.enabled is not None
        }
        complete = (
            self.defender_enabled is not None
            and self.real_time_protection_enabled is not None
            and self.antivirus_inventory_available
            and self.secure_boot_enabled is not None
            and expected_profiles.issubset(available_profiles)
        )
        if not complete:
            return "Incomplete: some Windows security checks are unavailable."
        return "No issues found in the checked items."


_SECURITY_COMMAND = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding
$errors = @()
$defenderEnabled = $null
$realTimeProtectionEnabled = $null
$antivirusProducts = @()
$antivirusInventoryAvailable = $false
$firewallProfiles = @()
$secureBootEnabled = $null

try {
    $defender = Get-MpComputerStatus -ErrorAction Stop
    $defenderEnabled = [bool]$defender.AntivirusEnabled
    $realTimeProtectionEnabled = [bool]$defender.RealTimeProtectionEnabled
} catch {
    $errors += "Microsoft Defender status: $($_.Exception.Message)"
}

try {
    $antivirusProducts = @(
        Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntivirusProduct -ErrorAction Stop |
            ForEach-Object { [string]$_.displayName }
    )
    $antivirusInventoryAvailable = $true
} catch {
    $errors += "Antivirus inventory: $($_.Exception.Message)"
}

try {
    $firewallProfiles = @(
        Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop |
            ForEach-Object {
                [PSCustomObject]@{
                    Name = [string]$_.Name
                    Enabled = [bool]$_.Enabled
                }
            }
    )
} catch {
    $errors += "Windows Firewall status: $($_.Exception.Message)"
}

try {
    $secureBootEnabled = [bool](Confirm-SecureBootUEFI -ErrorAction Stop)
} catch {
    $errors += "Secure Boot status: $($_.Exception.Message)"
}

$result = [PSCustomObject]@{
    DefenderEnabled = $defenderEnabled
    RealTimeProtectionEnabled = $realTimeProtectionEnabled
    AntivirusInventoryAvailable = $antivirusInventoryAvailable
    RegisteredAntivirus = @($antivirusProducts)
    FirewallProfiles = @($firewallProfiles)
    SecureBootEnabled = $secureBootEnabled
    Errors = @($errors)
}
ConvertTo-Json -InputObject $result -Depth 4 -Compress
"""


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _string_values(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    if not isinstance(value, list):
        return ()
    return tuple(str(item).strip() for item in value if str(item).strip())


def _parse_profiles(value: Any) -> tuple[FirewallProfile, ...]:
    if isinstance(value, dict):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        return ()

    profiles = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("Name")
        if isinstance(name, str) and name.strip():
            profiles.append(FirewallProfile(name.strip(), _optional_bool(item.get("Enabled"))))
    return tuple(profiles)


def _status_from_payload(payload: dict[str, Any]) -> WindowsSecurityStatus:
    inventory_available = payload.get("AntivirusInventoryAvailable") is True
    return WindowsSecurityStatus(
        defender_enabled=_optional_bool(payload.get("DefenderEnabled")),
        real_time_protection_enabled=_optional_bool(
            payload.get("RealTimeProtectionEnabled")
        ),
        antivirus_inventory_available=inventory_available,
        registered_antivirus=_string_values(payload.get("RegisteredAntivirus")),
        firewall_profiles=_parse_profiles(payload.get("FirewallProfiles")),
        secure_boot_enabled=_optional_bool(payload.get("SecureBootEnabled")),
        errors=_string_values(payload.get("Errors")),
    )


def collect_windows_security_status() -> WindowsSecurityStatus:
    if os.name != "nt":
        return WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
            errors=("Windows security checks are only available on Windows.",),
        )

    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _SECURITY_COMMAND,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
            errors=(f"Could not run Windows security checks: {exc}",),
        )

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        return WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
            errors=(detail or f"Windows security checks exited with code {result.returncode}.",),
        )

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
            errors=(f"Windows security results could not be parsed: {exc}",),
        )
    if not isinstance(payload, dict):
        return WindowsSecurityStatus(
            defender_enabled=None,
            real_time_protection_enabled=None,
            antivirus_inventory_available=False,
            registered_antivirus=(),
            firewall_profiles=(),
            secure_boot_enabled=None,
            errors=("Windows returned an unexpected security result format.",),
        )
    return _status_from_payload(payload)
