"""The double-click Windows setup: checks before changing anything, install, autostart, restart, stop, uninstall.
Uses a temporary folder and a test registry branch, never the real install."""

import os
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

import winreg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "edge-agent"))
import win_setup as ws  # noqa: E402

SERVER = "https://camtrack.example"


@pytest.fixture()
def pc(tmp_path, monkeypatch):
    branch = rf"Software\CamTrackTest-{uuid.uuid4().hex}"
    monkeypatch.setenv("CAMTRACK_SETUP_DIR", str(tmp_path / "Cam Track"))  # a space, like many Windows user names
    monkeypatch.setenv("CAMTRACK_SETUP_REG", branch)
    source = tmp_path / "CamTrackSetup.exe"
    source.write_bytes(b"program v1")
    yield tmp_path / "Cam Track", source, branch
    for sub in (r"\Run", r"\Uninstall\CamTrack", r"\Uninstall", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, branch + sub)
        except FileNotFoundError:
            pass


def _run_value(branch):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, branch + r"\Run") as key:
            return winreg.QueryValueEx(key, "CamTrack")[0]
    except FileNotFoundError:
        return None


def _wait(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return False


@pytest.mark.parametrize("code,server", [("ABC12", SERVER), ("ABC 12!", SERVER), ("ABC123", "http://camtrack.example"),
                                         ("ABC123", ""), ("ABC123", "camtrack.example")])
def test_bad_input_changes_nothing_on_the_pc(pc, code, server):
    folder, source, branch = pc
    with pytest.raises(ws.SetupError):
        ws.install(code, server, source=source, pair=lambda *a: pytest.fail("paired"), start=lambda e: pytest.fail("started"))
    assert not folder.exists() and _run_value(branch) is None


def test_install_copies_pairs_and_starts_at_sign_in_then_uninstalls(pc):
    folder, source, branch = pc
    seen = []
    exe = ws.install("abc-123", SERVER + "/", source=source, pair=lambda *a: seen.append(a), start=lambda e: seen.append(e))
    assert exe.read_bytes() == b"program v1"
    assert seen == [("ABC123", folder / "config.yaml", SERVER), exe]
    assert _run_value(branch) == f'"{exe}" --background'
    source.write_bytes(b"program v2")
    ws.install("ABC123", SERVER, source=source, pair=lambda *a: None, start=lambda e: None)
    assert exe.read_bytes() == b"program v2"  # opening a newer setup updates the install
    ws.delete_folder_after_exit(ws.uninstall())
    assert _run_value(branch) is None
    assert _wait(lambda: not folder.exists())


def test_a_folder_with_other_files_is_never_used_or_deleted(pc):
    folder, source, _ = pc
    folder.mkdir()
    (folder / "family.jpg").write_text("photo")
    with pytest.raises(ws.SetupError):
        ws.install("ABC123", SERVER, source=source, pair=lambda *a: None, start=lambda e: None)
    with pytest.raises(ws.SetupError):
        ws.uninstall()
    assert (folder / "family.jpg").read_text() == "photo"


def test_a_refused_code_keeps_a_working_install_running(pc):
    folder, source, branch = pc

    def refuse(*_):
        raise ws.SetupError("code expired")

    started = []
    with pytest.raises(ws.SetupError):
        ws.install("ABC123", SERVER, source=source, pair=refuse, start=started.append)
    assert started == [] and _run_value(branch) is None  # a first install that failed does not start itself
    ws.install("ABC123", SERVER, source=source, pair=lambda *a: None, start=lambda e: None)
    worker = threading.Thread(target=ws.run_background, args=(folder, [sys.executable, "-c", "import time; time.sleep(60)"]),
                              kwargs={"tick": 0.05})
    worker.start()
    assert _wait(lambda: ws.is_running(folder))
    with pytest.raises(ws.SetupError):
        ws.install("ABC123", SERVER, source=source, pair=refuse, start=started.append)
    assert started == [folder / ws.EXE_NAME]
    worker.join(20)
    assert not worker.is_alive()


def test_background_restarts_a_crashed_agent_runs_once_and_stops_cleanly(pc):
    folder, _, _ = pc
    ws.prepare_folder(folder)
    log = folder / "starts.txt"
    agent = [sys.executable, "-c", f"import time; open(r'{log}','a').write('x'); n=len(open(r'{log}').read()); time.sleep(0 if n<3 else 60)"]
    worker = threading.Thread(target=ws.run_background, args=(folder, agent), kwargs={"restart_delay": 0.1, "tick": 0.05})
    worker.start()
    assert _wait(lambda: log.exists() and log.read_text() == "xxx")
    assert ws.is_running(folder)
    assert ws.run_background(folder, [sys.executable, "-c", "raise SystemExit"]) == 0  # a second start does nothing
    ws.stop_background(folder)
    worker.join(20)
    assert not worker.is_alive() and not ws.is_running(folder) and log.read_text() == "xxx"


def _unpacked(temp, name, ours=True, age=7200):
    folder = temp / name
    (folder / "models").mkdir(parents=True)
    (folder / ws.PYTHON_DLL).write_bytes(b"x" * 1000)
    if ours:
        (folder / "setup_server.txt").write_text("")
        (folder / "models" / "yolox_nano.onnx").write_bytes(b"m")
    os.utime(folder, (time.time() - age,) * 2)
    return folder


def test_leftover_copies_are_deleted_but_never_other_programs_or_new_ones(tmp_path):
    old = [_unpacked(tmp_path, f"_MEI{n}") for n in (11, 12)]
    half_deleted = tmp_path / "camtrack-old-_MEI9"  # an earlier clean-up was cut short
    half_deleted.mkdir()
    keep = [_unpacked(tmp_path, "_MEI20", ours=False), _unpacked(tmp_path, "_MEI21", age=60), _unpacked(tmp_path, "photos")]
    assert ws.clean_leftovers(tmp_path) == 3
    assert not any(f.exists() for f in [*old, half_deleted])
    assert all((f / ws.PYTHON_DLL).exists() for f in keep)


def test_setup_installs_the_program_it_carries_not_itself(tmp_path, monkeypatch):
    assert ws.program_file() == Path(sys.executable)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert ws.program_file() == Path(sys.executable)  # the installed program, opened again
    (tmp_path / ws.EXE_NAME).write_bytes(b"program")
    assert ws.program_file() == tmp_path / ws.EXE_NAME


def test_a_copy_that_is_running_is_never_touched(tmp_path):
    import shutil
    import subprocess

    folder = _unpacked(tmp_path, "_MEI30")
    dll = folder / ws.PYTHON_DLL
    shutil.copy(Path(sys.base_prefix) / ws.PYTHON_DLL, dll)  # the real file, loaded the way the packaged program does
    os.utime(folder, (time.time() - 7200,) * 2)
    proc = subprocess.Popen([sys.executable, "-c", f"import ctypes, time; ctypes.WinDLL(r'{dll}'); print('up', flush=True); time.sleep(60)"],
                            stdout=subprocess.PIPE)
    assert proc.stdout.readline().strip() == b"up"
    try:
        assert ws.clean_leftovers(tmp_path) == 0
        assert (folder / "models" / "yolox_nano.onnx").exists() and dll.exists()
    finally:
        proc.kill()
        proc.wait()
    assert _wait(lambda: ws.clean_leftovers(tmp_path) == 1) and not folder.exists()


def test_a_program_that_is_still_closing_removes_its_own_copy(tmp_path):
    """Both deleting it at once showed the owner "Failed to remove temporary directory" and kept 90 MB on the PC."""
    import subprocess

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    folder = _unpacked(tmp_path, f"_MEI{proc.pid}2")  # nothing in it is open any more, but its program has not ended
    try:
        assert ws.clean_leftovers(tmp_path, min_age=0) == 0
        assert (folder / "setup_server.txt").exists() and folder.exists()
    finally:
        proc.kill()
        proc.wait()
    assert ws.clean_leftovers(tmp_path, min_age=0) == 1 and not folder.exists()


def test_background_cleans_up_while_it_runs(pc, monkeypatch):
    folder, _, _ = pc
    ws.prepare_folder(folder)
    calls = []
    monkeypatch.setattr(ws, "clean_leftovers", lambda *a, **k: calls.append(1))
    worker = threading.Thread(target=ws.run_background, args=(folder, [sys.executable, "-c", "import time; time.sleep(60)"]),
                              kwargs={"tick": 0.05})
    worker.start()
    assert _wait(lambda: calls)
    time.sleep(0.5)
    ws.stop_background(folder)
    worker.join(20)
    assert calls == [1]  # once at the start, then hourly
