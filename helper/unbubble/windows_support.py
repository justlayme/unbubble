"""Everything Windows-specific: Apple's iPhone driver, real folders, file dialogs, start at sign-in.

Windows can only talk to iPhones through Apple Mobile Device Service. Apple publishes it on its own
as the `Apple.AppleMobileDeviceSupport` winget package (the driver without iTunes), so the helper
can install it in one click: winget shows the Windows admin prompt and does the rest.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

IS_WINDOWS = sys.platform == "win32"
SERVICE = "Apple Mobile Device Service"
WINGET_ID = "Apple.AppleMobileDeviceSupport"
STORE_FALLBACK = "ms-windows-store://pdp/?productid=9NP83LWLPZ9K"  # Apple Devices, includes the same driver
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Unbubble"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW


def _run(args: list[str], timeout: float = 15) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          creationflags=NO_WINDOW if IS_WINDOWS else 0)


# ---- Apple driver -----------------------------------------------------------------------------

def driver_status() -> dict:
    """`installed` and `running` for Apple Mobile Device Service; always ready off Windows."""
    if not IS_WINDOWS:
        return {"installed": True, "running": True, "winget": False}
    try:
        out = _run(["sc", "query", SERVICE]).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    installed = "SERVICE_NAME" in out
    return {"installed": installed, "running": "RUNNING" in out, "winget": winget_available()}


def winget_available() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return _run(["winget", "--version"]).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


async def install_driver(progress: Callable[[str, str], None]) -> dict:
    """Install Apple's driver with winget. Windows shows its admin prompt; we wait for the service."""
    if not IS_WINDOWS:
        return {"ok": True}
    if not winget_available():
        os.startfile(STORE_FALLBACK)  # type: ignore[attr-defined]
        return {"ok": False, "fallback": "store"}
    progress("installing", "Installing Apple's iPhone driver. Choose Yes if Windows asks.")
    proc = await asyncio.create_subprocess_exec(
        "winget", "install", "--exact", "--id", WINGET_ID, "--silent",
        "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, creationflags=NO_WINDOW,
    )
    output, _ = await proc.communicate()
    text = output.decode(errors="replace")
    if proc.returncode != 0 and "already installed" not in text.lower():
        if "cancel" in text.lower() or "denied" in text.lower():
            return {"ok": False, "reason": "declined"}
        return {"ok": False, "reason": "failed", "detail": text[-400:]}
    progress("starting", "Starting the driver")
    for _ in range(30):
        status = driver_status()
        if status["running"]:
            return {"ok": True}
        if status["installed"]:
            _run(["sc", "start", SERVICE])
        await asyncio.sleep(1)
    return {"ok": False, "reason": "not_running"}


# ---- folders ------------------------------------------------------------------------------------

def documents_dir() -> Path:
    """The real Documents folder (respects OneDrive redirection and moved libraries)."""
    if IS_WINDOWS:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        documents = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        path = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(documents), 0, None, ctypes.byref(path)) == 0:
            try:
                return Path(path.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(path)
    docs = Path.home() / "Documents"
    return docs if docs.exists() else Path.home()


# Folders that a program copies to its servers, by the names those programs give them.
_CLOUD = re.compile(r"onedrive( - .+)?|dropbox( \(.+\))?|google ?drive|icloud ?drive|iclouddrive|box sync|pcloud ?drive|creative cloud files", re.I)


def _in_cloud(parts: Sequence[str]) -> bool:
    """Whether one of the folders of a path is one of these. Whole names are compared: "OneDriveBackup" is just a folder."""
    low = [p.casefold() for p in parts]
    if any(_CLOUD.fullmatch(p) for p in low):
        return True
    # On a Mac everything is below ~/Library. Google Drive for Windows makes a disk with "My Drive" on it.
    mac = any(a == "library" and b in ("mobile documents", "cloudstorage") for a, b in zip(low, low[1:], strict=False))
    return mac or len(low) > 1 and low[1] in ("my drive", "shared drives")


def is_cloud_synced(path: Path) -> bool:
    """True when a folder is inside iCloud Drive, OneDrive, Dropbox or Google Drive, and so would
    upload private messages."""
    roots = [Path(r) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if (r := os.environ.get(k))]
    for p in {path, path.resolve()}:  # a folder can be a link into one of them
        if _in_cloud(p.parts) or any(os.path.normcase(r) in map(os.path.normcase, (p, *p.parents)) for r in roots):
            return True
    return False


def choose_folder(initial: Path) -> Optional[str]:
    """Native folder picker. Returns None if the person cancels."""
    try:
        if IS_WINDOWS:
            script = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
                "$d.Description = 'Choose where to save your messages';"
                "$d.UseDescriptionForTitle = $true;"
                f"$d.SelectedPath = '{str(initial).replace(chr(39), chr(39) * 2)}';"
                "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false};"
                "if ($d.ShowDialog($f) -eq 'OK') { [Console]::Out.Write($d.SelectedPath) }"
            )
            r = _run(["powershell", "-NoProfile", "-STA", "-Command", script], timeout=600)
        elif sys.platform == "darwin":
            r = _run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Choose where to save your messages")'],
                     timeout=600)
        else:
            r = _run(["zenity", "--file-selection", "--directory", f"--filename={initial}/"], timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        return None
    chosen = r.stdout.strip()
    return chosen or None


def choose_video(initial: Path) -> Optional[str]:
    """Native file picker for a screen recording. Returns None if the person cancels."""
    return choose_file(initial, "Choose your screen recording", "Screen recordings", ("mp4", "mov", "m4v"))


def choose_file(initial: Path, title: str, what: str, suffixes: tuple[str, ...]) -> Optional[str]:
    """Native file picker. The words are ours, never a page's: they end up in a script."""
    patterns = [f"*.{x}" for x in suffixes]
    try:
        if IS_WINDOWS:
            script = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d = New-Object System.Windows.Forms.OpenFileDialog;"
                f"$d.Title = '{title}';"
                f"$d.Filter = '{what} ({';'.join(patterns)})|{';'.join(patterns)}|All files (*.*)|*.*';"
                f"$d.InitialDirectory = '{str(initial).replace(chr(39), chr(39) * 2)}';"
                "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false};"
                "if ($d.ShowDialog($f) -eq 'OK') { [Console]::Out.Write($d.FileName) }"
            )
            r = _run(["powershell", "-NoProfile", "-STA", "-Command", script], timeout=600)
        elif sys.platform == "darwin":
            types = ", ".join(f'"{x}"' for x in suffixes)
            r = _run(["osascript", "-e", f'POSIX path of (choose file with prompt "{title}" of type {{{types}}})'], timeout=600)
        else:
            r = _run(["zenity", "--file-selection", f"--title={title}", f"--file-filter={' '.join(patterns)}", f"--filename={initial}/"], timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        return None
    chosen = r.stdout.strip()
    return chosen or None


def videos_dir() -> Path:
    """Where Windows puts videos imported from an iPhone (falls back to Downloads, then home)."""
    home = Path.home()
    for candidate in (home / "Pictures", home / "Videos", home / "Downloads"):
        if candidate.is_dir():
            return candidate
    return home


def reveal(path: Path) -> None:
    if IS_WINDOWS:
        subprocess.Popen(["explorer", str(path)], creationflags=NO_WINDOW)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ---- start at sign-in ---------------------------------------------------------------------------

def _exe() -> str:
    return sys.executable if getattr(sys, "frozen", False) else f'"{sys.executable}" -m unbubble'


def start_at_signin() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_start_at_signin(on: bool) -> None:
    if not IS_WINDOWS:
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            exe = _exe()
            value = f'"{exe}" --background' if getattr(sys, "frozen", False) else f"{exe} --background"
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, value)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except OSError:
                pass


def installed_by_installer() -> bool:
    """The installer records itself here; it already asked about starting at sign-in."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Unbubble"):
            return True
    except OSError:
        return False


def longpath(path: Path) -> str:
    """Extended-length form on Windows, so deep attachment paths don't hit the 260-character limit."""
    p = str(Path(path).absolute())
    if IS_WINDOWS and not p.startswith("\\\\?\\"):
        return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p
    return p


def remove(path: Path) -> None:
    """Delete a file of ours, if it is there."""
    try:
        os.unlink(longpath(path))
    except FileNotFoundError:
        pass


def remove_folder(path: Path) -> None:
    """Delete a folder of ours with everything in it, if it is there. Raises when some of it is left."""
    def unlock(func, name, _) -> None:
        # Windows doesn't delete a file that can only be read, and a copied photo can be one.
        if not IS_WINDOWS or func not in (os.unlink, os.rmdir):
            raise  # noqa: PLE0704 - called while the error is handled
        os.chmod(name, stat.S_IWRITE)
        func(name)

    how = {"onexc" if sys.version_info >= (3, 12) else "onerror": unlock}
    for attempt in range(4):
        try:
            shutil.rmtree(longpath(path), **how)
            return
        except FileNotFoundError:
            if not os.path.lexists(longpath(path)):
                return
        except OSError:
            if attempt == 3:
                raise
        time.sleep(0.1 * (attempt + 1))  # a virus scanner can have a new file open for a moment
    if os.path.lexists(longpath(path)):
        raise OSError(f"{path.name} couldn't be deleted")


def stored_file(path: Optional[Path | str]) -> Optional[Path]:
    """The file at `path` in a form every later open/stat/copy can use, or None if it isn't there.

    Use this for every existence check: files are written through `longpath`, so on Windows a very
    long path that was stored would look missing to a plain `exists()`."""
    if not path:
        return None
    full = longpath(Path(path))
    try:
        return Path(full) if os.path.isfile(full) else None
    except (OSError, ValueError):
        return None
