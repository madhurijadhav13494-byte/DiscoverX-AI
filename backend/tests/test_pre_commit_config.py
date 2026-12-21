from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PRE_COMMIT_CONFIG = REPO_ROOT / ".pre-commit-config.yaml"


def _load_pre_commit_config() -> dict:
    assert PRE_COMMIT_CONFIG.is_file(), f"Missing {PRE_COMMIT_CONFIG}"
    data = yaml.safe_load(PRE_COMMIT_CONFIG.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_pre_commit_config_structure() -> None:
    config = _load_pre_commit_config()
    repos = config.get("repos")
    assert isinstance(repos, list) and len(repos) > 0

    for entry in repos:
        assert isinstance(entry, dict)
        assert isinstance(entry.get("repo"), str) and entry["repo"]
        if entry["repo"] != "local":
            assert isinstance(entry.get("rev"), str) and entry["rev"]
        hooks = entry.get("hooks")
        assert isinstance(hooks, list) and len(hooks) > 0
        for hook in hooks:
            assert isinstance(hook, dict)
            assert isinstance(hook.get("id"), str) and hook["id"]


def test_pre_commit_includes_lint_format_and_secret_scan() -> None:
    config = _load_pre_commit_config()
    hook_ids = {hook["id"] for entry in config["repos"] for hook in entry["hooks"]}

    # Lint hooks
    assert "ruff" in hook_ids
    assert "frontend-eslint" in hook_ids

    # Format / hygiene hooks
    assert "black" in hook_ids
    assert "trailing-whitespace" in hook_ids
    assert "end-of-file-fixer" in hook_ids

    # Secret scan hooks
    assert "gitleaks" in hook_ids
    assert "detect-private-key" in hook_ids
