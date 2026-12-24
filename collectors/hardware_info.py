from __future__ import annotations

import gc
import ipaddress
import json
import platform
import socket
import subprocess
import time
from typing import Any
import psutil

try:
    import pythoncom  # type: ignore
    import wmi  # type: ignore
except ImportError:
    pythoncom = None
    wmi = None

try:
    import win32api  # type: ignore
except ImportError:
    win32api = None


def _clean(value: Any, fallback: str = "N/A") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _memory_type_name(code: Any) -> str:
    mapping = {
        20: "DDR",
        21: "DDR2",
        22: "FB-DIMM",
        24: "DDR3",
        26: "DDR4",
        34: "DDR5",
    }
    try:
        return mapping.get(int(code), f"Type {code}")
    except (TypeError, ValueError):
        return "Unknown"


def _monitor_id_text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        characters = []
        for code in value:
            try:
                number = int(code)
            except (TypeError, ValueError):
                continue
            if number:
                characters.append(chr(number))
        text = "".join(characters).strip()
        return text or "N/A"
    return _clean(value)


def _monitor_instance_key(value: Any) -> str:
    key = _clean(value, "").casefold()
    prefix, separator, suffix = key.rpartition("_")
    return prefix if separator and suffix.isdigit() else key


def _monitor_device_key(value: Any) -> str:
    parts = _clean(value, "").split("\\")
    return parts[1].casefold() if len(parts) > 1 else ""


def _monitor_connection_name(value: Any) -> str:
    mapping = {
        -1: "Other",
        0: "VGA",
        1: "S-Video",
        2: "Composite",
        3: "Component",
        4: "DVI",
        5: "HDMI",
        6: "LVDS",
        8: "D-JPN",
        9: "SDI",
        10: "DisplayPort",
        11: "Embedded DisplayPort",
        12: "UDI",
        13: "Embedded UDI",
        14: "SDTV Dongle",
        15: "Miracast",
        16: "Indirect Wired",
        17: "Indirect Virtual",
        18: "DisplayPort USB",
    }
    try:
        return mapping.get(int(value), "Unknown")
    except (TypeError, ValueError):
        return "Unknown"


def _collect_display_modes(data: dict[str, Any]) -> dict[str, dict[str, str]]:
    if win32api is None:
        return {}

    modes: dict[str, dict[str, str]] = {}
    adapter_index = 0
    while True:
        try:
            adapter = win32api.EnumDisplayDevices(None, adapter_index, 0)
        except win32api.error as exc:
            if adapter_index == 0:
                data["display_errors"].append(f"Windows display enumeration: {exc}")
            break
        adapter_index += 1

        if not int(adapter.StateFlags) & 1:
            continue

        try:
            settings = win32api.EnumDisplaySettings(adapter.DeviceName, -1)
            resolution = f"{settings.PelsWidth} x {settings.PelsHeight}"
            refresh_rate = f"{settings.DisplayFrequency} Hz" if settings.DisplayFrequency else "N/A"
        except win32api.error as exc:
            data["display_errors"].append(f"Windows display mode: {exc}")
            resolution = "N/A"
            refresh_rate = "N/A"

        monitor_index = 0
        while True:
            try:
                monitor = win32api.EnumDisplayDevices(adapter.DeviceName, monitor_index, 0)
            except win32api.error as exc:
                if monitor_index == 0:
                    data["display_errors"].append(f"Windows monitor enumeration: {exc}")
                break
            monitor_index += 1

            if not int(monitor.StateFlags) & 1:
                continue
            device_key = _monitor_device_key(monitor.DeviceID)
            if device_key:
                modes[device_key] = {
                    "resolution": resolution,
                    "refresh_rate": refresh_rate,
                }

    return modes


def _collect_displays(connection: Any, data: dict[str, Any]) -> None:
    display_modes = _collect_display_modes(data)
    desktop_monitors = []
    try:
        desktop_monitors = list(connection.Win32_DesktopMonitor())
    except Exception as exc:
        data["display_errors"].append(f"Windows monitor details: {exc}")

    desktop_by_instance = {
        _monitor_instance_key(getattr(monitor, "PNPDeviceID", None)): monitor
        for monitor in desktop_monitors
        if _monitor_instance_key(getattr(monitor, "PNPDeviceID", None))
    }

    try:
        monitor_wmi = wmi.WMI(namespace=r"root\wmi")
        identifiers = list(monitor_wmi.WmiMonitorID())
        basic_params = {
            _monitor_instance_key(getattr(item, "InstanceName", None)): item
            for item in monitor_wmi.WmiMonitorBasicDisplayParams()
        }
        connections = {
            _monitor_instance_key(getattr(item, "InstanceName", None)): item
            for item in monitor_wmi.WmiMonitorConnectionParams()
        }

        for item in identifiers:
            if not getattr(item, "Active", True):
                continue

            instance_name = _monitor_id_text(getattr(item, "UserFriendlyName", None))
            product_code = _monitor_id_text(getattr(item, "ProductCodeID", None))
            instance_key = _monitor_instance_key(getattr(item, "InstanceName", None))
            model_name = instance_name if instance_name != "N/A" else product_code
            physical_size = basic_params.get(instance_key)
            size_inches = None
            if physical_size is not None:
                width_cm = float(getattr(physical_size, "MaxHorizontalImageSize", 0) or 0)
                height_cm = float(getattr(physical_size, "MaxVerticalImageSize", 0) or 0)
                if width_cm > 0 and height_cm > 0:
                    size_inches = round((width_cm**2 + height_cm**2) ** 0.5 / 2.54, 1)

            desktop_monitor = desktop_by_instance.get(instance_key)
            width = getattr(desktop_monitor, "ScreenWidth", None) if desktop_monitor else None
            height = getattr(desktop_monitor, "ScreenHeight", None) if desktop_monitor else None
            resolution = f"{width} x {height}" if width and height else "N/A"
            display_mode = display_modes.get(_monitor_device_key(getattr(item, "InstanceName", None)), {})
            resolution = display_mode.get("resolution", resolution)
            refresh_rate = display_mode.get("refresh_rate", "N/A")
            connection_item = connections.get(instance_key)
            connection_type = _monitor_connection_name(
                getattr(connection_item, "VideoOutputTechnology", None)
            )

            data["displays"].append(
                {
                    "name": f"Monitor {len(data['displays']) + 1}",
                    "model": model_name,
                    "manufacturer": _monitor_id_text(getattr(item, "ManufacturerName", None)),
                    "serial": _monitor_id_text(getattr(item, "SerialNumberID", None)),
                    "size_inches": size_inches,
                    "connection": connection_type,
                    "resolution": resolution,
                    "refresh_rate": refresh_rate,
                }
            )
    except Exception as exc:
        data["display_errors"].append(f"Monitor EDID details: {exc}")

    if not data["displays"]:
        for monitor in desktop_monitors:
            width = getattr(monitor, "ScreenWidth", None)
            height = getattr(monitor, "ScreenHeight", None)
            data["displays"].append(
                {
                    "name": f"Monitor {len(data['displays']) + 1}",
                    "model": _clean(getattr(monitor, "MonitorType", None)),
                    "manufacturer": _clean(getattr(monitor, "MonitorManufacturer", None)),
                    "serial": _clean(getattr(monitor, "PNPDeviceID", None)),
                    "size_inches": None,
                    "connection": "Unknown",
                    "resolution": f"{width} x {height}" if width and height else "N/A",
                    "refresh_rate": "N/A",
                }
            )


def _network_ip_scope(value: str) -> str:
    address = ipaddress.ip_address(value.split("%", 1)[0])
    if address.is_global:
        return "Public"
    if address.version == 4 and any(
        address in network
        for network in (
            ipaddress.ip_network("10.0.0.0/8"),
            ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16"),
        )
    ):
        return "Private"
    if address.version == 6 and address in ipaddress.ip_network("fc00::/7"):
        return "Private"
    return "Reserved / shared"


def _fallback_network_adapters(data: dict[str, Any]) -> None:
    try:
        for name, interface_addresses in psutil.net_if_addrs().items():
            addresses = []
            mac_address = "N/A"
            for item in interface_addresses:
                if item.family == getattr(psutil, "AF_LINK", object()):
                    mac_address = _clean(item.address)
                    continue
                if item.family not in (socket.AF_INET, socket.AF_INET6):
                    continue
                address = _clean(item.address, "")
                try:
                    parsed_address = ipaddress.ip_address(address.split("%", 1)[0])
                except ValueError:
                    continue
                subnet = "N/A"
                if item.netmask:
                    try:
                        subnet = str(
                            ipaddress.ip_interface(
                                f"{address.split('%', 1)[0]}/{item.netmask}"
                            ).network
                        )
                    except ValueError:
                        pass
                addresses.append(
                    {
                        "ip": address,
                        "subnet": subnet,
                        "version": parsed_address.version,
                        "scope": _network_ip_scope(address),
                    }
                )
            if addresses:
                search_text = name.casefold()
                kind = (
                    "Wi-Fi"
                    if any(token in search_text for token in ("wi-fi", "wifi", "wireless"))
                    else "Ethernet"
                    if any(token in search_text for token in ("ethernet", "lan"))
                    else "Other"
                )
                data["network_adapters"].append(
                    {
                        "name": name,
                        "description": name,
                        "kind": kind,
                        "status": "Unknown",
                        "physical": False,
                        "mac_address": mac_address,
                        "addresses": addresses,
                        "gateways": [],
                    }
                )
        data["network_errors"].append("Default gateway details are unavailable in the fallback scan.")
    except (OSError, psutil.Error) as exc:
        data["network_errors"].append(f"Network interface scan: {exc}")


def _collect_network_adapters(data: dict[str, Any]) -> None:
    command = r"""
$ErrorActionPreference = 'Stop'
$configurations = @(Get-NetIPConfiguration | ForEach-Object {
    [PSCustomObject]@{
        Name = $_.InterfaceAlias
        Description = $_.InterfaceDescription
        Status = [string]$_.NetAdapter.Status
        Physical = [bool]$_.NetAdapter.HardwareInterface
        MacAddress = $_.NetAdapter.MacAddress
        Medium = [string]$_.NetAdapter.NdisPhysicalMedium
        MediaType = [string]$_.NetAdapter.MediaType
        IPv4Address = @($_.IPv4Address | ForEach-Object { $_.IPAddress })
        IPv4Prefix = @($_.IPv4Address | ForEach-Object { $_.PrefixLength })
        IPv6Address = @($_.IPv6Address | ForEach-Object { $_.IPAddress })
        IPv6Prefix = @($_.IPv6Address | ForEach-Object { $_.PrefixLength })
        Gateways = @($_.IPv4DefaultGateway | ForEach-Object { $_.NextHop }) +
                   @($_.IPv6DefaultGateway | ForEach-Object { $_.NextHop })
    }
})
ConvertTo-Json -InputObject $configurations -Depth 4 -Compress
"""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        configurations = json.loads(result.stdout)
        if isinstance(configurations, dict):
            configurations = [configurations]
        if not isinstance(configurations, list):
            raise ValueError("Windows returned an invalid network configuration.")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError) as exc:
        data["network_errors"].append(f"Windows network configuration: {exc}")
        _fallback_network_adapters(data)
        return

    for config in configurations:
        name = _clean(config.get("Name"), "Network adapter")
        description = _clean(config.get("Description"), name)
        search_text = " ".join(
            (
                name,
                description,
                str(config.get("Medium") or ""),
                str(config.get("MediaType") or ""),
            )
        ).casefold()
        if any(token in search_text for token in ("wi-fi", "wifi", "wireless", "802.11")):
            kind = "Wi-Fi"
        elif any(token in search_text for token in ("ethernet", "802.3", "lan")):
            kind = "Ethernet"
        else:
            kind = "Other"

        addresses = []
        for address_key, prefix_key in (
            ("IPv4Address", "IPv4Prefix"),
            ("IPv6Address", "IPv6Prefix"),
        ):
            raw_addresses = config.get(address_key) or []
            raw_prefixes = config.get(prefix_key) or []
            if isinstance(raw_addresses, str):
                raw_addresses = [raw_addresses]
            if isinstance(raw_prefixes, (str, int)):
                raw_prefixes = [raw_prefixes]
            for index, raw_address in enumerate(raw_addresses):
                address = _clean(raw_address, "")
                try:
                    parsed_address = ipaddress.ip_address(address.split("%", 1)[0])
                except ValueError:
                    continue
                subnet = "N/A"
                if index < len(raw_prefixes):
                    try:
                        subnet = str(
                            ipaddress.ip_interface(
                                f"{address.split('%', 1)[0]}/{raw_prefixes[index]}"
                            ).network
                        )
                    except ValueError:
                        pass
                addresses.append(
                    {
                        "ip": address,
                        "subnet": subnet,
                        "version": parsed_address.version,
                        "scope": _network_ip_scope(address),
                    }
                )

        raw_gateways = config.get("Gateways") or []
        if isinstance(raw_gateways, str):
            raw_gateways = [raw_gateways]
        gateways = []
        for raw_gateway in raw_gateways:
            gateway = _clean(raw_gateway, "")
            try:
                ipaddress.ip_address(gateway.split("%", 1)[0])
            except ValueError:
                continue
            if gateway not in gateways:
                gateways.append(gateway)

        raw_status = _clean(config.get("Status"), "").casefold()
        status = "Connected" if raw_status == "up" else "Disconnected" if raw_status else "Unknown"
        data["network_adapters"].append(
            {
                "name": name,
                "description": description,
                "kind": kind,
                "status": status,
                "physical": bool(config.get("Physical")),
                "mac_address": _clean(config.get("MacAddress")),
                "addresses": addresses,
                "gateways": gateways,
            }
        )

    if not configurations:
        _fallback_network_adapters(data)


def _form_factor_name(code: Any) -> str:
    mapping = {
        0: "Unknown",
        1: "Other",
        2: "SIP",
        3: "DIP",
        4: "ZIP",
        5: "SOJ",
        6: "Proprietary",
        7: "SIMM",
        8: "DIMM",
        9: "TSOP",
        10: "PGA",
        11: "RIMM",
        12: "SODIMM",
        13: "SRIMM",
        14: "SMD",
        15: "SSMP",
        16: "QFP",
        17: "TQFP",
        18: "SOIC",
        19: "LCC",
        20: "PLCC",
        21: "BGA",
        22: "FPBGA",
        23: "LGA",
    }
    try:
        return mapping.get(int(code), "DIMM")
    except (TypeError, ValueError):
        return "DIMM"


def _cpu_architecture_name(code: Any) -> str:
    mapping = {
        0: "x86",
        1: "MIPS",
        2: "Alpha",
        3: "PowerPC",
        5: "ARM",
        6: "Itanium",
        9: "x64 (AMD64)",
        12: "ARM64",
    }
    try:
        return mapping.get(int(code), f"Architecture {code}")
    except (TypeError, ValueError):
        return platform.machine() or "Unknown"


def _disk_type(model: str, media_type: Any = None) -> str:
    try:
        if int(media_type) == 4:
            return "SSD"
        if int(media_type) == 3:
            return "HDD"
    except (TypeError, ValueError):
        pass

    description = f"{model} {media_type or ''}".lower()
    if "ssd" in description or "solid state" in description or "nvme" in description:
        return "SSD"
    if "hdd" in description:
        return "HDD"
    return "Drive"


def _storage_health_name(value: Any) -> str:
    mapping = {
        0: "Healthy",
        1: "Warning",
        2: "Unhealthy",
        5: "Unknown",
    }
    if isinstance(value, str) and not value.isdigit():
        return value
    try:
        return mapping.get(int(value), "Unknown")
    except (TypeError, ValueError):
        return "Unknown"


def _chassis_type_name(code: Any) -> str:
    mapping = {
        1: "Other",
        2: "Unknown",
        3: "Desktop",
        4: "Low Profile Desktop",
        5: "Pizza Box",
        6: "Mini Tower",
        7: "Tower",
        8: "Portable",
        9: "Laptop",
        10: "Notebook",
        11: "Handheld",
        12: "Docking Station",
        13: "All in One",
        14: "Sub Notebook",
        15: "Space-saving",
        16: "Lunch Box",
        17: "Main System Chassis",
        18: "Expansion Chassis",
        19: "SubChassis",
        20: "Bus Expansion Chassis",
        21: "Peripheral Chassis",
        22: "Storage Chassis",
        23: "Rack Mount Chassis",
        24: "Sealed-case PC",
        30: "Tablet",
        31: "Convertible",
        32: "Detachable",
        35: "Mini PC",
        36: "Stick PC",
    }
    try:
        return mapping.get(int(code), f"Chassis Type {code}")
    except (TypeError, ValueError):
        return "Unknown"


def _security_status_name(code: Any) -> str:
    mapping = {
        1: "Other",
        2: "Unknown",
        3: "None",
        4: "External Interface Locked Out",
        5: "External Interface Enabled",
    }
    try:
        return mapping.get(int(code), f"Status {code}")
    except (TypeError, ValueError):
        return "Unknown"


def _format_wmi_date(value: Any) -> str:
    text = _clean(value, "")
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[4:6]}/{text[6:8]}/{text[:4]}"
    return text or "N/A"


def format_uptime() -> str:
    seconds = max(0, int(time.time() - psutil.boot_time()))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    if days > 0:
        return f"Up {days}d {hours}h {minutes}m"
    if hours > 0:
        return f"Up {hours}h {minutes}m"
    return f"Up {minutes}m"


def _collect_disk_reliability(disks: list[dict[str, Any]], errors: list[str]) -> None:
    if not disks:
        return

    command = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding
$results = @(
    foreach ($physicalDisk in Get-PhysicalDisk -ErrorAction Stop) {
        $counter = $null
        $counterError = $null
        try {
            $counter = $physicalDisk | Get-StorageReliabilityCounter -ErrorAction Stop
        } catch {
            $counterError = $_.Exception.Message
        }
        [PSCustomObject]@{
            DeviceId = [int]$physicalDisk.DeviceId
            HealthStatus = [string]$physicalDisk.HealthStatus
            OperationalStatus = [string]($physicalDisk.OperationalStatus -join ', ')
            PowerOnHours = $counter.PowerOnHours
            Temperature = $counter.Temperature
            Wear = $counter.Wear
            ReadErrorsUncorrected = $counter.ReadErrorsUncorrected
            WriteErrorsUncorrected = $counter.WriteErrorsUncorrected
            ReliabilityError = $counterError
        }
    }
)
ConvertTo-Json -InputObject $results -Compress -Depth 3
"""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        errors.append(f"Drive reliability query failed: {exc}")
        return

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
        errors.append(f"Drive reliability query failed: {message}")
        return

    try:
        counters = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        errors.append(f"Drive reliability data could not be parsed: {exc}")
        return

    if isinstance(counters, dict):
        counters = [counters]
    if not isinstance(counters, list):
        errors.append("Drive reliability query returned an unexpected data format.")
        return

    disks_by_id = {int(disk["device_id"]): disk for disk in disks}
    for counter in counters:
        if not isinstance(counter, dict):
            continue
        try:
            device_id = int(counter["DeviceId"])
        except (KeyError, TypeError, ValueError):
            errors.append("Drive reliability data is missing a valid device ID.")
            continue
        disk = disks_by_id.get(device_id)
        if disk is None:
            errors.append(f"Drive reliability data returned unknown device ID {device_id}.")
            continue

        disk["health_status"] = _storage_health_name(counter.get("HealthStatus"))
        disk["operational_status"] = _clean(counter.get("OperationalStatus"), "Unknown")
        disk["power_on_hours"] = counter.get("PowerOnHours")
        disk["temperature_c"] = counter.get("Temperature")
        disk["wear_percent"] = counter.get("Wear")
        disk["read_errors_uncorrected"] = counter.get("ReadErrorsUncorrected")
        disk["write_errors_uncorrected"] = counter.get("WriteErrorsUncorrected")
        disk["reliability_error"] = _clean(counter.get("ReliabilityError"), "")


def _collect_system_info_data() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    cpu_freq = psutil.cpu_freq()

    os_release = platform.release()
    os_short = f"{platform.system()} {os_release}".strip()

    data: dict[str, Any] = {
        "overview": {
            "hostname": socket.gethostname(),
            "os": f"{platform.system()} {os_release} ({platform.version()})",
            "os_short": os_short,
            "uptime": format_uptime(),
            "arch": platform.machine(),
            "cpu_name": platform.processor() or "Unknown CPU",
            "cpu_cores_logical": psutil.cpu_count(logical=True) or 0,
            "cpu_cores_physical": psutil.cpu_count(logical=False) or 0,
            "cpu_percent": psutil.cpu_percent(interval=0.2),
            "cpu_mhz": round(cpu_freq.current, 1) if cpu_freq else 0.0,
            "cpu_max_mhz": round(cpu_freq.max, 1) if cpu_freq else 0.0,
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "ram_available_gb": round(vm.available / (1024**3), 2),
            "ram_used_gb": round(vm.used / (1024**3), 2),
            "ram_percent": vm.percent,
        },
        "cpu_details": {},
        "ram_modules": [],
        "disks": [],
        "displays": [],
        "display_errors": [],
        "logical_drives": [],
        "storage_errors": [],
        "network_adapters": [],
        "network_errors": [],
        "motherboard": {},
        "bios": {},
        "chassis": {},
        "system_slots": [],
    }

    for partition in psutil.disk_partitions():
        drive = partition.device.rstrip("\\")
        try:
            usage = psutil.disk_usage(partition.mountpoint)
        except OSError as exc:
            data["storage_errors"].append(f"{partition.mountpoint}: {exc}")
            continue

        data["logical_drives"].append(
            {
                "drive": drive,
                "name": "Local Disk",
                "type": partition.fstype or "Unknown",
                "total_gb": round(usage.total / (1024**3), 2),
                "free_gb": round(usage.free / (1024**3), 2),
                "used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else 0.0,
                "used_bytes": usage.used,
                "free_bytes": usage.free,
                "total_bytes": usage.total,
            }
        )

    _collect_network_adapters(data)
    if wmi is None or platform.system() != "Windows":
        return data

    try:
        c = wmi.WMI()
        _collect_displays(c, data)
        for volume in c.Win32_LogicalDisk():
            drive = _clean(getattr(volume, "DeviceID", "")).upper()
            name = _clean(getattr(volume, "VolumeName", None), "Local Disk")
            for logical_drive in data["logical_drives"]:
                if logical_drive["drive"].upper() == drive:
                    logical_drive["name"] = name

        for os_item in c.Win32_OperatingSystem():
            caption = _clean(getattr(os_item, "Caption", ""), "")
            if caption:
                data["overview"]["os_short"] = caption.replace("Microsoft ", "").strip()
            break

        for proc in c.Win32_Processor():
            data["overview"]["cpu_name"] = _clean(proc.Name, data["overview"]["cpu_name"])
            data["overview"]["cpu_mhz"] = float(getattr(proc, "CurrentClockSpeed", 0) or 0)
            data["overview"]["cpu_max_mhz"] = float(getattr(proc, "MaxClockSpeed", 0) or 0)
            data["cpu_details"] = {
                "processor_id": _clean(getattr(proc, "ProcessorId", None)),
                "socket": _clean(getattr(proc, "SocketDesignation", None)),
                "name": _clean(getattr(proc, "Name", None), data["overview"]["cpu_name"]),
                "caption": _clean(getattr(proc, "Caption", None)),
                "manufacturer": _clean(getattr(proc, "Manufacturer", None)),
                "description": _clean(getattr(proc, "Description", None)),
                "device_id": _clean(getattr(proc, "DeviceID", None)),
                "unique_id": _clean(getattr(proc, "UniqueId", None)),
                "version": _clean(getattr(proc, "Version", None)),
                "status": _clean(getattr(proc, "Status", None)),
                "address_width": f"{proc.AddressWidth} bit" if getattr(proc, "AddressWidth", None) else "N/A",
                "data_width": f"{proc.DataWidth} bit" if getattr(proc, "DataWidth", None) else "N/A",
                "architecture": _cpu_architecture_name(getattr(proc, "Architecture", None)),
                "max_clock": f"{getattr(proc, 'MaxClockSpeed', 0) or 0} MHz",
                "current_clock": f"{getattr(proc, 'CurrentClockSpeed', 0) or 0} MHz",
            }
            break

        for mem in c.Win32_PhysicalMemory():
            cap_bytes = int(mem.Capacity) if mem.Capacity else 0
            cap_gb = round(cap_bytes / (1024**3), 2)
            cap_label = f"{int(cap_gb)} GB" if cap_gb.is_integer() else f"{cap_gb} GB"

            voltage = (
                f"{int(mem.ConfiguredVoltage) / 1000:.2f}V"
                if getattr(mem, "ConfiguredVoltage", None)
                else "N/A"
            )
            data_width = (
                f"{mem.DataWidth} bits"
                if getattr(mem, "DataWidth", None)
                else "64 bits"
            )

            raw_speed = getattr(mem, "ConfiguredClockSpeed", None) or getattr(mem, "Speed", None)
            speed_mhz = f"{raw_speed} MHz" if raw_speed else "N/A"

            raw_type = getattr(mem, "SMBIOSMemoryType", None) or getattr(mem, "MemoryType", None)
            serial_num = _clean(getattr(mem, "SerialNumber", None), "N/A")

            data["ram_modules"].append(
                {
                    "locator": _clean(mem.DeviceLocator),
                    "bank": _clean(mem.BankLabel),
                    "capacity_gb": cap_gb,
                    "capacity_label": cap_label,
                    "type": _memory_type_name(raw_type),
                    "speed": speed_mhz,
                    "form_factor": _form_factor_name(getattr(mem, "FormFactor", None)),
                    "data_width": data_width,
                    "manufacturer": _clean(mem.Manufacturer),
                    "part_number": _clean(mem.PartNumber),
                    "serial_number": serial_num,
                    "voltage": voltage,
                }
            )

        disk_storage_info: dict[int, dict[str, Any]] = {}
        try:
            storage_wmi = wmi.WMI(namespace=r"root\Microsoft\Windows\Storage")
            for physical_disk in storage_wmi.MSFT_PhysicalDisk():
                device_id = getattr(physical_disk, "DeviceId", None)
                if device_id is None:
                    continue
                disk_storage_info[int(device_id)] = {
                    "media_type": getattr(physical_disk, "MediaType", None),
                    "health_status": _storage_health_name(getattr(physical_disk, "HealthStatus", None)),
                    "operational_status": _clean(getattr(physical_disk, "OperationalStatus", None), "Unknown"),
                }
        except Exception as exc:
            data["storage_errors"].append(f"Windows drive health detection: {exc}")

        partition_counts: dict[int, int] = {}
        for partition in c.Win32_DiskPartition():
            disk_index = getattr(partition, "DiskIndex", None)
            if disk_index is not None:
                partition_counts[int(disk_index)] = partition_counts.get(int(disk_index), 0) + 1

        disk_volumes: dict[int, set[str]] = {}
        try:
            for association in c.Win32_LogicalDiskToPartition():
                partition = association.Antecedent
                logical_disk = association.Dependent
                disk_index = int(partition.DiskIndex)
                disk_volumes.setdefault(disk_index, set()).add(_clean(logical_disk.DeviceID))
        except Exception as exc:
            data["storage_errors"].append(f"Physical disk volume mapping: {exc}")

        for disk in c.Win32_DiskDrive():
            disk_index = int(getattr(disk, "Index", -1))
            size_bytes = int(disk.Size) if disk.Size else 0
            size_gb = round(size_bytes / (1024**3), 2)
            model = _clean(disk.Model)
            storage_info = disk_storage_info.get(disk_index, {})
            volumes = sorted(disk_volumes.get(disk_index, set()))
            volume_ids = {name.upper() for name in volumes}
            volume_data = [
                volume
                for volume in data["logical_drives"]
                if volume.get("drive", "").upper() in volume_ids
            ]
            volume_total_bytes = sum(int(volume.get("total_bytes", 0) or 0) for volume in volume_data)
            volume_free_bytes = sum(int(volume.get("free_bytes", 0) or 0) for volume in volume_data)
            data["disks"].append(
                {
                    "device_id": disk_index,
                    "model": model,
                    "interface": _clean(disk.InterfaceType),
                    "type": _disk_type(model, storage_info.get("media_type")),
                    "size_gb": size_gb,
                    "serial": _clean(getattr(disk, "SerialNumber", None)),
                    "firmware": _clean(getattr(disk, "FirmwareRevision", None)),
                    "status": _clean(getattr(disk, "Status", None)),
                    "health_status": storage_info.get("health_status", "Unknown"),
                    "operational_status": storage_info.get("operational_status", "Unknown"),
                    "partitions": partition_counts.get(disk_index, 0),
                    "sectors": _clean(getattr(disk, "TotalSectors", None)),
                    "volumes": volumes,
                    "volume_total_bytes": volume_total_bytes,
                    "volume_free_bytes": volume_free_bytes,
                    "volume_used_pct": (
                        round((volume_total_bytes - volume_free_bytes) / volume_total_bytes * 100, 1)
                        if volume_total_bytes
                        else 0.0
                    ),
                }
            )

        _collect_disk_reliability(data["disks"], data["storage_errors"])

        for board in c.Win32_BaseBoard():
            data["motherboard"] = {
                "manufacturer": _clean(board.Manufacturer),
                "product": _clean(board.Product),
                "version": _clean(board.Version),
                "serial": _clean(board.SerialNumber),
                "status": _clean(getattr(board, "Status", None)),
                "tag": _clean(getattr(board, "Tag", None)),
                "hosting_board": "Yes" if getattr(board, "HostingBoard", False) else "No",
                "primary_bus": _clean(getattr(board, "PrimaryBusType", None)),
                "secondary_bus": _clean(getattr(board, "SecondaryBusType", None)),
            }
            break

        for bios in c.Win32_BIOS():
            data["bios"] = {
                "vendor": _clean(bios.Manufacturer),
                "name": _clean(getattr(bios, "Name", None)),
                "version": _clean(bios.SMBIOSBIOSVersion),
                "release_date": _format_wmi_date(getattr(bios, "ReleaseDate", None)),
                "serial": _clean(getattr(bios, "SerialNumber", None)),
                "status": _clean(getattr(bios, "Status", None)),
                "primary": "Yes" if getattr(bios, "PrimaryBIOS", False) else "No",
                "smbios_version": (
                    f"{getattr(bios, 'SMBIOSMajorVersion')}.{getattr(bios, 'SMBIOSMinorVersion')}"
                    if getattr(bios, "SMBIOSMajorVersion", None) is not None
                    and getattr(bios, "SMBIOSMinorVersion", None) is not None
                    else "N/A"
                ),
            }
            break

        for enclosure in c.Win32_SystemEnclosure():
            chassis_types = getattr(enclosure, "ChassisTypes", None) or ()
            data["chassis"] = {
                "manufacturer": _clean(getattr(enclosure, "Manufacturer", None)),
                "type": _chassis_type_name(chassis_types[0] if chassis_types else None),
                "serial": _clean(getattr(enclosure, "SerialNumber", None)),
                "lock_present": "Yes" if getattr(enclosure, "LockPresent", False) else "No",
                "security_status": _security_status_name(getattr(enclosure, "SecurityStatus", None)),
                "version": _clean(getattr(enclosure, "Version", None)),
            }
            break

        for slot in c.Win32_SystemSlot():
            data["system_slots"].append(
                {
                    "designation": _clean(getattr(slot, "SlotDesignation", None)),
                    "name": _clean(getattr(slot, "Name", None), "System Slot"),
                    "usage": _clean(getattr(slot, "CurrentUsage", None)),
                    "status": _clean(getattr(slot, "Status", None)),
                }
            )
    except Exception as exc:
        data["wmi_error"] = str(exc)

    return data


def collect_system_info() -> dict[str, Any]:
    should_initialize_com = (
        pythoncom is not None and wmi is not None and platform.system() == "Windows"
    )
    if should_initialize_com:
        pythoncom.CoInitialize()
    try:
        return _collect_system_info_data()
    finally:
        if should_initialize_com:
            gc.collect()
            pythoncom.CoUninitialize()