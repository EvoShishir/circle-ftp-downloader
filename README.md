# Circle FTP Downloader

Windows GUI downloader for CircleFTP series downloads.

The supported GUI app is `circle-ftp-downloader.py`. It uses Python's standard library, Tkinter for the GUI, and `urllib` with a `ThreadPoolExecutor` for concurrent downloads.

The repo also contains `circle-ftp-downloader-cli.py`, an older CLI version that uses third-party packages listed in `requirements.txt`.

## Features

- Enter a CircleFTP series ID and fetch available seasons.
- Select seasons with checkboxes.
- Use `Select All` and `Clear` for season selection.
- Choose a download folder.
- Control concurrent downloads.
- Resume partial downloads when the server supports byte ranges.
- Compare local file size with remote `Content-Length` before skipping files.
- Track per-file status, progress, size, and download speed.
- Cancel an active download run.
- View logs in the GUI.

## Requirements

- Windows.
- Python 3.10 or newer recommended.
- Tkinter, which is included with the standard Python.org Windows installer.
- Third-party packages from `requirements.txt` if you want to run the CLI version.
- Network access to `new.circleftp.net`.

Install dependencies with:

```powershell
pip install -r requirements.txt
```

The GUI itself does not need these third-party packages, but installing them keeps both the GUI and CLI entry points usable.

## Run From Source

From the project folder:

```powershell
python circle-ftp-downloader.py
```

If `python` is not available, install Python from the official Python website and make sure `Add python.exe to PATH` is enabled during installation.

## Recommended Local Setup

Use a virtual environment even though the GUI currently has no third-party runtime packages. That keeps packaging tools and future dependencies isolated from your global Python installation.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python circle-ftp-downloader.py
```

## Run The CLI Version

Install dependencies first:

```powershell
pip install -r requirements.txt
```

Then run:

```powershell
python circle-ftp-downloader-cli.py
```

The CLI is still considered legacy. If it remains a supported entry point, it should be maintained and tested alongside the GUI instead of being left as a half-supported fallback.

## Current Launcher

`CircleFtpDownloader.exe` is a lightweight launcher for `circle-ftp-downloader.py`.

Important: this launcher is not a fully standalone packaged executable. It still depends on a usable Python runtime being available.

Keep these files together when using the launcher:

```text
CircleFtpDownloader.exe
circle-ftp-downloader.py
```

## Build A Standalone Windows Exe

Build on Windows from a clean virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller
pyinstaller --onefile --windowed --name CircleFtpDownloader circle-ftp-downloader.py
```

The packaged executable will be created at:

```text
dist\CircleFtpDownloader.exe
```

Use `--windowed` for the GUI build so Windows does not open a console window behind the app.

## Antivirus And Distribution Notes

PyInstaller `--onefile` executables can trigger antivirus warnings, especially when unsigned. For real distribution, use code signing and publish checksums for released builds.

Do not distribute the lightweight launcher as if it were a standalone application. That is misleading and will create support issues on machines without Python.

## Legacy CLI Script

`circle-ftp-downloader-cli.py` is an older CLI version and is not the recommended app path. Its dependencies are included in `requirements.txt` so it can still run.

For a cleaner long-term project layout, split GUI, CLI, and build dependencies into separate files such as `requirements.txt`, `requirements-cli.txt`, and `requirements-build.txt`.
