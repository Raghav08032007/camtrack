"""Double-click setup for a shop's Windows PC (CamTrackSetup.exe, built by scripts/build_agent_exe.py --setup).

CamTrackSetup.exe is small apart from CamTrack.exe, which it carries as one file: its window is on screen before
antivirus programs start on the hundreds of files inside CamTrack.exe (over 2 minutes the first time on one PC).
The owner opens the file and types the pairing code from the app. Setup copies CamTrack.exe to
%LOCALAPPDATA%\\CamTrack, pairs, starts the agent and starts it again each time this user signs in to Windows.
No administrator rights are needed, so nothing runs while nobody is signed in.

  CamTrackSetup.exe                      the setup window
  CamTrackSetup.exe --setup-code ABC123  the same without a window (exit code 0 = connected)
  CamTrack.exe --background              keeps the agent running (used at sign-in)
  CamTrack.exe --uninstall [--quiet]     stops it and removes it, with the recordings on this PC

CAMTRACK_SETUP_DIR and CAMTRACK_SETUP_REG change the folder and registry branch, so tests never touch a real install.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

import msvcrt
import winreg

APP = "CamTrack"
EXE_NAME = "CamTrack.exe"
MARKER = "camtrack-install.txt"
CODE_RX = re.compile(r"^[A-Z0-9]{6}$")
PYTHON_DLL = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
NO_WINDOW = subprocess.CREATE_NO_WINDOW
logger = logging.getLogger("camtrack.setup")


class SetupError(Exception):
    """A problem to show to the owner in plain words."""


def install_dir() -> Path:
    return Path(os.environ.get("CAMTRACK_SETUP_DIR") or Path(os.environ["LOCALAPPDATA"]) / APP)


def _reg_root() -> str:
    return os.environ.get("CAMTRACK_SETUP_REG") or r"Software\Microsoft\Windows\CurrentVersion"


def program_file() -> Path:
    """CamTrack.exe: carried inside CamTrackSetup.exe, or this very program when the installed one is opened."""
    inside = Path(getattr(sys, "_MEIPASS", "")) / EXE_NAME
    return inside if hasattr(sys, "_MEIPASS") and inside.is_file() else Path(sys.executable)


def built_in_server() -> str:
    """The server address baked in when the file was built; empty in a build without one."""
    try:
        return (Path(getattr(sys, "_MEIPASS", "")) / "setup_server.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def clean_code(text: str) -> str:
    code = re.sub(r"[\s-]", "", text).upper()
    if not CODE_RX.match(code):
        raise SetupError("The pairing code is 6 letters and numbers, shown in the CamTrack app.")
    return code


def clean_server(text: str) -> str:
    server = text.strip().rstrip("/")
    parts = urlsplit(server)
    local = parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")  # testing on one PC
    if not parts.hostname or not (parts.scheme == "https" or local):
        raise SetupError("The server address must start with https://")
    return server


# --- files -----------------------------------------------------------------------------------------------------

def prepare_folder(folder: Path) -> None:
    """Uninstall deletes this folder, so only a folder that is new, empty or already CamTrack's is accepted."""
    if folder.exists() and any(folder.iterdir()) and not (folder / MARKER).exists():
        raise SetupError(f"The folder {folder} already holds other files. Move them, then try again.")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text("Made by CamTrack setup. Uninstalling CamTrack deletes this folder.\n", encoding="utf-8")


def copy_program(source: Path, folder: Path) -> Path:
    target = folder / EXE_NAME
    if source.resolve() == target.resolve():
        return target
    part = target.with_suffix(".new")
    shutil.copyfile(source, part)
    for _ in range(20):  # Windows can hold the old file for a moment after it stops
        try:
            os.replace(part, target)
            return target
        except PermissionError:
            time.sleep(0.5)
    raise SetupError("CamTrack is still running and could not be updated. Restart this PC, then try again.")


def _process_runs(pid: int) -> bool:
    """A process that exists but may not be opened (error 5, access denied) counts as running."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE: only to see whether it has ended
    if not handle:
        return ctypes.get_last_error() == 5
    try:
        return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def _still_closing(folder: Path) -> bool:
    """The folder is called _MEI, the process id of its program, and one more digit. That program deletes the folder as
    its last step, and shows the owner a warning if someone else is deleting it at the same moment."""
    match = re.fullmatch(r"_MEI(\d+)\d", folder.name)
    return bool(match) and _process_runs(int(match.group(1)))


def clean_leftovers(temp: Optional[Path] = None, min_age: float = 1800.0) -> int:
    """Delete the unpacked copies (about 220 MB each) that CamTrack left in the temp folder when it was ended by a
    power cut, a shutdown or taskkill. Other programs built the same way use the same folder names, so only folders
    with CamTrack's own files are touched. A copy that may still be unpacking is too young, and one that is running has
    its Python file loaded, which Windows then refuses to open for writing (renaming the folder would be allowed, so
    that proves nothing). Returns how many were deleted."""
    own = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else None
    temp = temp or (own.parent if own else None)
    if temp is None:
        return 0
    count = 0
    for folder in [*temp.glob("_MEI*"), *temp.glob("camtrack-old-*")]:
        try:
            if folder == own or folder.is_symlink() or not folder.is_dir():
                continue
            if folder.name.startswith("_MEI"):
                if not ((folder / "setup_server.txt").is_file()
                        and ((folder / "models" / "yolox_nano.onnx").is_file() or (folder / EXE_NAME).is_file())):
                    continue
                if time.time() - folder.stat().st_mtime < min_age:
                    continue
                if _still_closing(folder):
                    continue
                with open(folder / PYTHON_DLL, "r+b"):
                    pass  # not running
                folder = folder.rename(temp / f"camtrack-old-{folder.name}")
            shutil.rmtree(folder)
            count += 1
        except OSError:
            continue  # in use, or not ours to delete; the next round tries again
    if count:
        logger.info("Deleted %s leftover program folder(s)", count)
    return count


# --- registry (this Windows user only) ---------------------------------------------------------------------------

def register(exe: Path) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _reg_root() + r"\Run") as key:
        winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, f'"{exe}" --background')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _reg_root() + rf"\Uninstall\{APP}") as key:
        for name, value in (("DisplayName", "CamTrack camera connection"), ("Publisher", APP), ("DisplayIcon", str(exe)),
                            ("InstallLocation", str(exe.parent)), ("UninstallString", f'"{exe}" --uninstall')):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def unregister() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _reg_root() + r"\Run", 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP)
    except FileNotFoundError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _reg_root() + rf"\Uninstall\{APP}")
    except FileNotFoundError:
        pass


# --- keeping the agent running -----------------------------------------------------------------------------------

class RunLock:
    """Held by the one background process of an install. Windows frees it even if that process crashes."""

    def __init__(self, folder: Path) -> None:
        self.path, self.file = folder / "running.lock", None

    def take(self) -> bool:
        handle = open(self.path, "a+b")
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            return False
        self.file = handle
        return True

    def release(self) -> None:
        if self.file:
            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            self.file.close()
            self.file = None


def is_running(folder: Path) -> bool:
    if not folder.exists():
        return False
    lock = RunLock(folder)
    if lock.take():
        lock.release()
        return False
    return True


def stop_background(folder: Path, timeout: float = 30.0) -> None:
    """Ask the background process to stop (it closes the agent it started) and wait for it."""
    if not is_running(folder):
        return
    flag = folder / "stop"
    flag.touch()
    deadline = time.monotonic() + timeout
    while is_running(folder):
        if time.monotonic() > deadline:
            flag.unlink(missing_ok=True)
            raise SetupError("CamTrack did not stop. Restart this PC, then try again.")
        time.sleep(0.3)
    flag.unlink(missing_ok=True)


def _child_env() -> dict[str, str]:
    # Without this, a one-file program started by itself would share (and lose) its parent's unpacked files.
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def run_background(folder: Path, agent_cmd: list[str], restart_delay: float = 5.0, tick: float = 1.0) -> int:
    """Run the agent and start it again if it stops, until the stop file appears."""
    lock = RunLock(folder)
    if not lock.take():
        return 0  # already running
    flag = folder / "stop"
    flag.unlink(missing_ok=True)
    delay = restart_delay
    cleaned = float("-inf")
    try:
        while not flag.exists():
            proc = subprocess.Popen(agent_cmd, cwd=folder, env=_child_env(), creationflags=NO_WINDOW)
            started = time.monotonic()
            logger.info("Started the agent (pid %s)", proc.pid)
            while proc.poll() is None and not flag.exists():
                if time.monotonic() - cleaned > 3600:
                    clean_leftovers()
                    cleaned = time.monotonic()
                time.sleep(tick)
            if proc.poll() is None:
                # /T: the one-file program is a small starter with the real program under it
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
                proc.wait(timeout=15)
                break
            if time.monotonic() - started > 120:
                delay = restart_delay
            logger.warning("The agent stopped (exit %s); starting it again in %.0f s", proc.returncode, delay)
            until = time.monotonic() + delay
            while time.monotonic() < until and not flag.exists():
                time.sleep(min(tick, 0.2))
            delay = min(60.0, delay * 2)
    finally:
        lock.release()
    return 0


def start_background(exe: Path) -> None:
    subprocess.Popen([str(exe), "--background"], cwd=exe.parent, env=_child_env(), close_fds=True,
                     creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
    deadline = time.monotonic() + 300  # an antivirus program may check every file inside it the first time
    while not is_running(exe.parent):
        if time.monotonic() > deadline:
            raise SetupError("CamTrack was installed but did not start. Restart this PC to start it.")
        time.sleep(0.5)


# --- install and uninstall ---------------------------------------------------------------------------------------

def _pair(code: str, config: Path, server: str) -> None:
    from pairing import pair_with_code

    try:
        pair_with_code(code, str(config), server=server)
    except SystemExit as exc:  # the agent reports pairing errors this way
        raise SetupError(str(exc).replace("Pairing failed: ", "")) from None
    except Exception as exc:
        raise SetupError(f"Could not reach CamTrack ({type(exc).__name__}). Check this PC's internet connection.") from None


def install(code: str, server: str, say: Callable[[str], None] = lambda text: None,
            source: Optional[Path] = None, pair: Callable[[str, Path, str], None] = _pair,
            start: Callable[[Path], None] = start_background) -> Path:
    code, server = clean_code(code), clean_server(server)  # checked before anything on the PC changes
    folder = install_dir()
    say("Installing…")
    prepare_folder(folder)
    was_running = is_running(folder)
    stop_background(folder)
    exe = copy_program(source or program_file(), folder)
    say("Connecting to CamTrack…")
    try:
        pair(code, folder / "config.yaml", server)
    except SetupError:
        if was_running:  # a mistyped code must not switch off a PC that was working
            start(exe)
        raise
    say("Starting… The first time this can take a few minutes, while Windows checks the program. Please keep this window open.")
    register(exe)
    start(exe)
    return exe


def uninstall() -> Path:
    """Stop and unregister. The caller then calls delete_folder_after_exit as its last step."""
    folder = install_dir()
    if not (folder / MARKER).exists():
        raise SetupError("CamTrack is not installed for this Windows user.")
    stop_background(folder)
    unregister()
    clean_leftovers(min_age=0)
    return folder


def delete_folder_after_exit(folder: Path) -> None:
    """This program runs from the folder, so a small command keeps trying for a minute until it has closed."""
    subprocess.Popen(f'cmd /c "for /l %i in (1,1,30) do @if exist "{folder}" (ping -n 3 127.0.0.1 >nul & '
                     f'rmdir /s /q "{folder}" 2>nul)"', cwd=os.environ.get("SystemRoot", "C:\\"),
                     env=_child_env(), creationflags=NO_WINDOW, close_fds=True)


# --- window ------------------------------------------------------------------------------------------------------

def setup_window() -> None:
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("CamTrack setup")
    root.resizable(False, False)
    box = ttk.Frame(root, padding=24)
    box.grid()
    ttk.Label(box, text="Connect this PC to CamTrack", font=("Segoe UI", 15, "bold")).grid(sticky="w")
    ttk.Label(box, text="Use a PC on the same network as your cameras. In the CamTrack app, open\n"
                        "Cameras & Sites, Add camera, Show pairing code.", font=("Segoe UI", 10)).grid(sticky="w", pady=(6, 14))
    ttk.Label(box, text="Pairing code", font=("Segoe UI", 10, "bold")).grid(sticky="w")
    code = ttk.Entry(box, font=("Consolas", 18), width=12)
    code.grid(sticky="w", pady=(2, 10))
    code.focus_set()
    baked = built_in_server()
    server = tk.StringVar(value=baked)
    if not baked:
        ttk.Label(box, text="CamTrack server address", font=("Segoe UI", 10, "bold")).grid(sticky="w")
        ttk.Entry(box, textvariable=server, font=("Segoe UI", 11), width=44).grid(sticky="w", pady=(2, 10))
    status = tk.StringVar(value="This PC is already set up. Type a new code only to connect it again."
                          if (install_dir() / "config.yaml").exists() else "")
    button = ttk.Button(box, text="Connect")
    button.grid(sticky="w", pady=(4, 8), ipadx=14, ipady=6)
    ttk.Label(box, textvariable=status, font=("Segoe UI", 10), wraplength=430, justify="left").grid(sticky="w")
    news: list[tuple[str, bool]] = []  # filled by the worker thread; only the window thread touches the window

    def work(typed_code: str, typed_server: str) -> None:
        try:
            install(typed_code, typed_server, say=lambda text: news.append((text, False)))
            news.append(("Connected. CamTrack now runs in the background and starts when you sign in to this PC. "
                         "You can close this window and go back to the app.", True))
        except SetupError as exc:
            news.append((str(exc), True))
        except Exception as exc:
            logger.exception("Setup failed")
            news.append((f"Setup could not finish ({type(exc).__name__}: {exc}).", True))

    def poll() -> None:
        while news:
            text, finished = news.pop(0)
            status.set(text)
            if finished:
                button.state(["!disabled"])
                return
        root.after(150, poll)

    def connect(_event: object = None) -> None:
        if button.instate(["disabled"]):
            return
        button.state(["disabled"])
        threading.Thread(target=work, args=(code.get(), server.get()), daemon=True).start()
        poll()

    button.configure(command=connect)
    root.bind("<Return>", connect)
    root.mainloop()


def uninstall_window() -> None:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    if not messagebox.askyesno("CamTrack", "Remove CamTrack from this PC?\n\nCameras will stop being watched, and the "
                                           "recordings kept on this PC will be deleted.", icon="warning", default="no"):
        return
    try:
        folder = uninstall()
        messagebox.showinfo("CamTrack", "CamTrack was removed from this PC.")
        delete_folder_after_exit(folder)
    except SetupError as exc:
        messagebox.showerror("CamTrack", str(exc))


# --- start -------------------------------------------------------------------------------------------------------

def log_to_file(folder: Path, name: str) -> None:
    """A windowed program has no console: printing would fail, and errors would be lost."""
    handler = RotatingFileHandler(folder / name, maxBytes=5_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", handlers=[handler])
    sys.stdout = sys.stdout or open(os.devnull, "w", encoding="utf-8")
    sys.stderr = sys.stderr or open(os.devnull, "w", encoding="utf-8")


def main(args: list[str]) -> Optional[int]:
    """Handle a setup command. None means: these are the agent's own arguments, run the agent."""
    if args and args[0] not in ("--setup-code", "--background", "--uninstall"):
        log_to_file(install_dir() if (install_dir() / MARKER).exists() else Path(os.environ["TEMP"]), "agent.log")
        return None
    folder = install_dir()
    if args[:1] == ["--background"]:
        log_to_file(folder, "background.log")
        return run_background(folder, [str(folder / EXE_NAME), "--config", str(folder / "config.yaml")])
    log_to_file(Path(os.environ["TEMP"]), "camtrack-setup.log")
    try:
        if not args:
            setup_window()
        elif args[0] == "--uninstall":
            if "--quiet" in args:
                delete_folder_after_exit(uninstall())
            else:
                uninstall_window()
        else:
            server = args[args.index("--server") + 1] if "--server" in args[:-1] else built_in_server()
            install(args[1] if len(args) > 1 else "", server)
    except SetupError as exc:
        logger.error("%s", exc)
        return 1
    return 0
