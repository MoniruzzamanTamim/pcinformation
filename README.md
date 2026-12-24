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

## Automatic updates

The packaged app checks GitHub Releases in the background when it starts. Open **Updates** from the sidebar or the top-bar **Update** button to see the installed/latest version. The app only downloads an update after you click **Download and restart**. It verifies the download against GitHub's SHA-256 asset digest before replacing the EXE and restarting.

The updater requires a published stable GitHub Release with an asset named exactly `CPUZX-PY.exe` and a GitHub SHA-256 digest. If the check or download fails, the Updates page shows the error; the release page is also available there. Running from Python source can check releases but cannot replace the Python interpreter; apply updates from the packaged EXE.

## Releasing a code update

Pushing source code to GitHub does **not** update existing EXE files. Publish a new GitHub Release with the built EXE so installed users can receive it in the app.

1. Make and save the code changes. Before building, open `ui\updater.py` and change `APP_VERSION` to the next version, for example `1.0.1`. Use a new version for every release.
2. Test the changes from the project directory:

   ```powershell
   python -m unittest discover -s tests
   python main.py
   ```

3. Build the Windows EXE:

   ```powershell
   python -m PyInstaller --noconfirm --clean --onefile --windowed --name CPUZX-PY --collect-all customtkinter --add-data "Image;Image" main.py
   ```

   Confirm that `dist\CPUZX-PY.exe` exists and opens on Windows.

4. Commit and push the source changes to the GitHub repository's `main` branch.
5. On GitHub, open the repository's **Releases** page and choose **Draft a new release**.
6. Create a tag that matches the app version, including the `v` prefix (for example, `v1.0.1`), and target the updated `main` branch.
7. Add release notes, then upload `dist\CPUZX-PY.exe`. Keep the uploaded filename exactly `CPUZX-PY.exe`.
8. Publish the release. Confirm the release is not marked as a pre-release and that the asset has a SHA-256 digest. The updater intentionally refuses assets without that digest.
9. Open the published release and verify that the tag, version, and EXE are correct. Users on an older packaged version will see the update on their next background check; they can open **Updates** and choose **Download and restart**.

Always publish the source changes and the matching EXE release. Users only receive the update after the GitHub Release is published; a normal code push by itself is not enough.
