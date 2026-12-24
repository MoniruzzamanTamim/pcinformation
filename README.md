# pcinformation

## CPUZX-PY

A Windows system information app for monitoring hardware, displays, storage, and network adapters.

## Run from source

1. Install Python and the dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

2. Start the app:

   ```powershell
   python main.py
   ```

## Build the Windows executable

From the project directory, run:

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name CPUZX-PY --collect-all customtkinter --add-data "Image;Image" main.py
```

The executable is written to `dist\CPUZX-PY.exe`. Run it on Windows; administrator permission is requested for drive health details.
