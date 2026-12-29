"""The double-click Windows setup: checks before changing anything, install, autostart, restart, stop, uninstall.
Uses a temporary folder and a test registry branch, never the real install."""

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
