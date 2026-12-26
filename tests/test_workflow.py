"""Workflow and packaging checks: Docker path handling and the demo command."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter-kit"
sys.path.insert(0, str(KIT))

from harness import cli as harness_cli  # noqa: E402
from harness import systems  # noqa: E402


def test_windows_drive_paths_are_mountable_by_docker():
    # Simulate Windows rules so the test runs on every CI platform.
    original = systems.os.name
    try:
        systems.os.name = "nt"
        assert systems.docker_host_path("C:\\work\\run") == "C:/work/run"
        assert systems.docker_host_path("D:/data/runs") == "D:/data/runs"
        assert systems.path_has_unsupported_colon("C:\\work\\run") is False
        assert systems.path_has_unsupported_colon("C:\\work\\a:b") is True
        assert systems.path_has_unsupported_colon("C:/work/run") is False
    finally:
        systems.os.name = original
    command = systems.docker_command("image:tag", "/tmp/run", "skit-test")
    assert "-v" in command
    assert "%s:/data:ro" % systems.docker_host_path("/tmp/run") in command


def test_posix_colon_paths_are_still_refused():
    original = systems.os.name
    try:
        systems.os.name = "posix"
        assert systems.path_has_unsupported_colon("/tmp/a:b") is True
        assert systems.path_has_unsupported_colon("/tmp/run") is False
    finally:
        systems.os.name = original


def test_harness_accepts_docker_paths_on_windows(tmp_path, monkeypatch):
    original = systems.os.name
    try:
        systems.os.name = "nt"
        monkeypatch.setattr(harness_cli.shutil, "which", lambda name: "docker.exe" if name == "docker" else None)
        monkeypatch.setattr(systems, "container_name", lambda: "skit-test")
        def fake_system(command, mode, stderr_path, container=None):
            return type(
                "FakeSystem",
                (),
                {"args": command, "mode": mode, "container": container},
            )()

        monkeypatch.setattr(harness_cli, "ProcessSystem", fake_system)
        args = harness_cli.build_parser().parse_args(
            [
                "run",
                "--docker-image",
                "test-image",
                "--out",
                "C:\\work\\run",
            ]
        )
        maker, mode = harness_cli._system_maker(args)
        assert mode == "docker"
        system, data_dir = maker("C:\\work\\run", "C:\\work\\run")
        assert data_dir == "/data"
        assert any("C:/work/run:/data:ro" in part for part in system.args)
    finally:
        systems.os.name = original


def test_the_demo_command_seeds_a_complete_saved_run(tmp_path):
    from app import cli

    args = cli.build_parser().parse_args(["demo", "--runs-dir", str(tmp_path / "runs")])
    assert args.func is cli.cmd_demo
    from scripts import seed_demo_ui

    result = seed_demo_ui.seed(str(tmp_path / "runs"))
    assert result["verdict"] == "Author"
    assert result["questions"] == 10
    run_dir = tmp_path / "runs" / result["run_id"]
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    records = [call for call in transcript["calls"] if call.get("method") == "record"]
    assert len(records) == 10
    assert report["verdict"] == "Author"
    # The run folder keeps its own repository snapshots, so evidence still works.
    assert (run_dir / "data" / "repos").is_dir()


def test_ci_has_both_linux_and_windows_jobs():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "runs-on: ubuntu-latest" in text
    assert "runs-on: windows-latest" in text
    assert "ruff check ." in text
    assert "pytest tests -q" in text
