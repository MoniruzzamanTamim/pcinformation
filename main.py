import ctypes
import os
import subprocess
import sys


def _ensure_administrator() -> None:
    if os.name != "nt" or ctypes.windll.shell32.IsUserAnAdmin():
        return

    if getattr(sys, "frozen", False):
        executable = sys.executable
        arguments = sys.argv[1:]
    else:
        executable = sys.executable
        arguments = [os.path.abspath(sys.argv[0]), *sys.argv[1:]]

    result = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        executable,
        subprocess.list2cmdline(arguments),
        os.getcwd(),
        1,
    )
    if result <= 32:
        ctypes.windll.user32.MessageBoxW(
            None,
            "Administrator permission is required to read drive health data.",
            "CPU ZX PY",
            0x10,
        )
        raise SystemExit(1)
    raise SystemExit(0)


def main() -> None:
    _ensure_administrator()
    from ui import HardwareApp

    app = HardwareApp()
    app.mainloop()


if __name__ == "__main__":
    main()
