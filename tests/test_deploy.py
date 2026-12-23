"""esp32/deploy.py: the one-command copy to a board, tested without a board (mpremote is replaced)."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ESP32 = ROOT / "esp32"
if str(ESP32) not in sys.path:
    sys.path.append(str(ESP32))

import deploy  # noqa: E402


class Recorder:
    """Stands in for subprocess.run: records the command, returns the given exit code."""

    def __init__(self, returncode=0):
        self.returncode = returncode
        self.calls = []

    def __call__(self, command, cwd=None):
        self.calls.append(command)
        return subprocess.CompletedProcess(command, self.returncode)


@pytest.fixture
def board(monkeypatch, tmp_path):
    """A filled-in secrets file and a recorded mpremote, which does not have to be installed."""
    secrets = tmp_path / "secrets.py"
    secrets.write_text('WIFI_SSID = "Test"\nWIFI_PASSWORD = "not-the-template"\n', encoding="utf-8")
    monkeypatch.setattr(deploy, "SECRETS", secrets)
    find_spec = deploy.importlib.util.find_spec
    monkeypatch.setattr(deploy.importlib.util, "find_spec",
                        lambda name, *args: object() if name == "mpremote" else find_spec(name, *args))
    recorder = Recorder()
    monkeypatch.setattr(deploy.subprocess, "run", recorder)
    return recorder


def copied(command):
    """{board folder: files} of the cp commands in one mpremote command line."""
    result = {}
    parts = " ".join(c if "\n" not in c else "<code>" for c in command).split(" + ")
    for part in parts:
        words = part.split()
        if "cp" in words:
            words = words[words.index("cp") + 1:]
            result.setdefault(words[-1], []).extend(words[:-1])
    return result


def test_copies_everything_in_one_session_then_checks(board, capsys):
    assert deploy.main(["COM9"]) == 0
    (command,) = board.calls
    assert command[:5] == [sys.executable, "-m", "mpremote", "connect", "COM9"]
    files = copied(command)
    assert files[":main.py"] == ["esp32/main.py"]
    assert "esp32/secrets.py" in files[":"]
    assert "src/models/io.py" not in sum(files.values(), [])  # PC only
    assert command[-2] == "exec" and "CHECK OK" in command[-1]
    assert "Press RST" in capsys.readouterr().out


def test_no_main(board):
    assert deploy.main(["COM9", "--no-main"]) == 0
    assert ":main.py" not in copied(board.calls[0])


def test_check_only_copies_nothing(board, monkeypatch):
    monkeypatch.setattr(deploy, "SECRETS", Path("does-not-exist.py"))  # not needed for a check
    assert deploy.main(["COM9", "--check"]) == 0
    command = board.calls[0]
    assert "cp" not in command and command[5] == "exec"


def test_missing_secrets_fails_before_mpremote(board, monkeypatch, capsys):
    monkeypatch.setattr(deploy, "SECRETS", Path("does-not-exist.py"))
    assert deploy.main(["COM9"]) == 1
    assert "secrets.py is missing" in capsys.readouterr().err
    assert board.calls == []


def test_unfilled_template_fails(board, monkeypatch, capsys):
    monkeypatch.setattr(deploy, "SECRETS", deploy.SECRETS_TEMPLATE)
    assert deploy.main(["COM9"]) == 1
    assert "still the template" in capsys.readouterr().err


def test_mpremote_failure_is_reported(board, capsys):
    board.returncode = 1
    assert deploy.main(["COM9"]) == 1
    err = capsys.readouterr().err
    assert "mpremote failed" in err and "board on COM9" in err


def test_board_code_is_valid_python_with_the_example_config():
    code = deploy.check_code()
    compile(code, "check", "exec")
    compile(deploy.MAKE_FOLDERS, "mkdir", "exec")
    assert "Ariel Tower" in code and "CONFIG_JSON" not in code


def imports_of(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            yield node.module


def module_file(name):
    """The repo file of a module the board imports, or None for a built-in one."""
    if name.split(".")[0] == "src":
        path = ROOT / Path(*name.split("."))
        return path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
    candidate = ESP32 / (name + ".py")
    return candidate if candidate.exists() or name == "secrets" else None


def test_every_module_the_board_imports_is_copied():
    copied_files = set(sum((files for _, files in deploy.FILES), [])) | {deploy.MAIN[0]}
    todo = [ESP32 / "main.py"]
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        assert path.relative_to(ROOT).as_posix() in copied_files, path
        if not path.exists():
            continue  # secrets.py: git-ignored, may be absent here
        for name in imports_of(path):
            parts = name.split(".")
            for k in range(1, len(parts) + 1):  # a package's __init__.py is needed too
                target = module_file(".".join(parts[:k]))
                if target is not None:
                    todo.append(target)
