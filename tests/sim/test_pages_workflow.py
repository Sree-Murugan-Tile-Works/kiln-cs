"""Guards on the GitHub Pages workflow: only `host` publishes, pull requests only test and build, permissions are
minimal and only GitHub's own actions are used. (No YAML library is installed, so these are text checks.)"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = (REPO / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
TRIGGERS = re.search(r"\non:\n(.*?)\npermissions:", WORKFLOW, re.S).group(1)       # the real trigger block, not the comments
STEPS = WORKFLOW.split("\njobs:\n")[1]                                              # everything after the comments


def test_runs_on_pull_requests_and_pushes_to_host_only():
    assert re.search(r"pull_request:\s*\n\s*branches: \[host\]", TRIGGERS)
    assert re.search(r"push:\s*\n\s*branches: \[host\]", TRIGGERS)
    assert "main" not in TRIGGERS and "showcase" not in TRIGGERS


def test_pull_requests_never_publish():
    deploy = WORKFLOW.split("  deploy:")[1]
    assert "if: github.event_name != 'pull_request'" in deploy
    upload_step = WORKFLOW.split("Upload the site")[1].split("- ")[0] if "Upload the site" in WORKFLOW else ""
    assert "if: github.event_name != 'pull_request'" in upload_step


def test_tests_and_build_run_before_anything_is_uploaded():
    order = [STEPS.index(text) for text in ("python -m pytest", "tools/build_pages.py", "upload-pages-artifact")]
    assert order == sorted(order)


def test_permissions_are_minimal_and_only_the_deploy_job_can_publish():
    top = WORKFLOW.split("jobs:")[0]
    assert "contents: read" in top and "pages: write" not in top and "id-token" not in top
    deploy = WORKFLOW.split("  deploy:")[1]
    assert "pages: write" in deploy and "id-token: write" in deploy


def test_only_githubs_own_actions_are_used_and_none_runs_unpinned_code_from_elsewhere():
    used = re.findall(r"uses:\s*([^\s@]+)@(\S+)", WORKFLOW)
    assert used, "no actions found"
    assert all(owner.startswith("actions/") for owner, _ in used), used
    assert all(re.fullmatch(r"v\d+", version) for _, version in used), used
    assert "secrets." not in WORKFLOW


def test_publishing_guide_lists_the_one_time_settings():
    guide = (REPO / "project" / "publishing.md").read_text(encoding="utf-8")
    for needle in ("Source: GitHub Actions", "Deployment branches", "`host`", "`showcase`", "pull request"):
        assert needle in guide, needle
