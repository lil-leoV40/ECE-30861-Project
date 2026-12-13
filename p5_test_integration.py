"""Build and run the existing watermark tests in a Linux container."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree


REPO_ROOT = Path(__file__).resolve().parent
IMAGE = "p5-watermark-tests:local"
TEST_MODULES = (
    "test_hosted_integration.py",
    "group5_tests/test_audio_watermark.py",
    "group5_tests/test_video_watermark.py",
    "group5_tests/test_video_edges.py",
    # Self-tests for the cross-team tester (added December 12, 2026). Inside the
    # image ffprobe and audiowmark exist, so none of them may skip.
    "pod_system_tester/selftest",
)


class RequireAllTests:
    def __init__(self):
        self.skipped = False

    def pytest_collectreport(self, report):
        self.skipped |= report.skipped

    def pytest_runtest_logreport(self, report):
        self.skipped |= report.skipped

    def pytest_sessionfinish(self, session, exitstatus):
        if self.skipped and exitstatus == 0:
            session.exitstatus = 1


def run_tests(arguments):
    import pytest

    return pytest.main([*TEST_MODULES, "-p", "no:cacheprovider", *arguments],
                       plugins=[RequireAllTests()])


def write_json_report(xml_path):
    suite = ElementTree.parse(xml_path).getroot().find("testsuite")
    results = []
    for case in suite.findall("testcase"):
        result = {
            "name": case.attrib["name"],
            "class": case.attrib.get("classname", ""),
            "seconds": float(case.attrib.get("time", 0)),
            "status": "passed",
        }
        for tag, status in (("error", "error"), ("failure", "failed"), ("skipped", "skipped")):
            details = case.findall(tag)
            if details:
                result["status"] = status
                result["details"] = [
                    {"message": detail.get("message", ""), "output": detail.text or ""}
                    for detail in details
                ]
                break
        results.append(result)

    report = {
        "summary": {
            "test_cases": len(results),
            "junit_total": int(suite.attrib["tests"]),
            "passed": sum(result["status"] == "passed" for result in results),
            "failures": int(suite.attrib["failures"]),
            "errors": int(suite.attrib["errors"]),
            "skipped": int(suite.attrib["skipped"]),
            "seconds": float(suite.attrib["time"]),
        },
        "results": results,
    }
    output = xml_path.with_suffix(".json")
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output


def run_container(arguments, switch_engine, reuse_image):
    docker = shutil.which("docker")
    if docker is None:
        print("Docker is required. Install and start Docker, then retry.", file=sys.stderr)
        return 1

    def engine_type():
        result = subprocess.run([docker, "info", "--format", "{{.OSType}}"],
                                capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else ""

    engine = engine_type()
    if sys.platform == "win32" and not engine:
        subprocess.run([docker, "desktop", "start"], check=True)
        engine = engine_type()

    if sys.platform == "win32" and engine == "windows" and switch_engine:
        subprocess.run([docker, "desktop", "engine", "use", "linux"], check=True)
        engine = engine_type()

    if engine != "linux":
        print("A running Linux Docker engine is required. On Windows, use "
              "--switch-engine to allow switching Docker Desktop.", file=sys.stderr)
        return 1

    if not reuse_image:
        subprocess.run([docker, "build", "-t", IMAGE, "."], cwd=REPO_ROOT, check=True)
    reports = REPO_ROOT / "p5-test-reports"
    reports.mkdir(exist_ok=True)
    run_directory = Path(tempfile.mkdtemp(prefix="run-", dir=reports))
    report = run_directory / "results.xml"

    command = (
        'python -m pip install --disable-pip-version-check --no-cache-dir '
        '--target /tmp/test-deps -r requirements-dev.txt && '
        'PYTHONPATH=/tmp/test-deps:/workspace python p5_test_integration.py '
        '--inside-container "$@"'
    )
    container_user = []
    if sys.platform == "linux":
        container_user = ["--user", f"{os.getuid()}:{os.getgid()}"]

    result = subprocess.run([
        docker, "run", "--rm", *container_user,
        "--mount", f"type=bind,source={REPO_ROOT},target=/workspace,readonly",
        "--mount", f"type=bind,source={run_directory},target=/reports",
        "--workdir", "/workspace",
        "--entrypoint", "sh", IMAGE, "-c", command, "p5-tests",
        *arguments, "--junitxml=/reports/results.xml",
    ])
    if report.is_file():
        json_report = write_json_report(report)
        report.unlink()
        print(f"Test report: {json_report}")
    else:
        print("No test report was generated. See the container output.", file=sys.stderr)
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--switch-engine", action="store_true",
                        help="Allow switching Docker Desktop to Linux containers on Windows.")
    parser.add_argument("--reuse-image", action="store_true",
                        help="Use the existing local test image without rebuilding it.")
    parser.add_argument("--inside-container", action="store_true", help=argparse.SUPPRESS)
    options, pytest_arguments = parser.parse_known_args()

    if options.inside_container:
        return run_tests(["-rs", *pytest_arguments])

    try:
        return run_container(pytest_arguments, options.switch_engine, options.reuse_image)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Docker setup failed: {error}", file=sys.stderr)
        return getattr(error, "returncode", 1)


if __name__ == "__main__":
    raise SystemExit(main())
