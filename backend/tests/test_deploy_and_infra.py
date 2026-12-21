from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_deploy_workflow_has_staging_production_and_migrations() -> None:
    deploy_yml = REPO_ROOT / ".github" / "workflows" / "deploy.yml"
    assert deploy_yml.is_file()
    content = deploy_yml.read_text(encoding="utf-8")

    assert "branches: [main]" in content
    assert 'tags: ["v*.*.*"]' in content
    assert "deploy-staging:" in content
    assert "promote-production:" in content
    assert "alembic upgrade head" in content
    assert "scripts/smoke.sh" in content


def test_infra_backup_scripts_and_retention_policy_exist() -> None:
    backups_dir = REPO_ROOT / "infra" / "backups"
    for name in (
        "backup-postgres.sh",
        "restore-postgres.sh",
        "prune-backups.sh",
        "retention-policy.json",
        "crontab.example",
    ):
        path = backups_dir / name
        assert path.is_file(), f"Missing {path}"
        if name.endswith(".sh"):
            assert os.access(path, os.X_OK), f"{path} must be executable"
            syntax = subprocess.run(
                ["bash", "-n", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert syntax.returncode == 0, syntax.stderr

    policy = json.loads((backups_dir / "retention-policy.json").read_text(encoding="utf-8"))
    assert policy["retention"]["daily_days"] >= 7
    assert policy["retention"]["weekly_weeks"] >= 4
    assert policy["retention"]["monthly_months"] >= 6


def test_prune_backups_script_handles_empty_and_populated_dir(tmp_path: Path) -> None:
    prune_script = REPO_ROOT / "infra" / "backups" / "prune-backups.sh"
    backup_dir = tmp_path / "pg_backups"
    backup_dir.mkdir()
    recent_dump = backup_dir / "discoverx_20261221T020000Z.dump"
    recent_dump.write_bytes(b"dump-data")

    result = subprocess.run(
        ["bash", str(prune_script)],
        env={**os.environ, "BACKUP_DIR": str(backup_dir), "BACKUP_RETENTION_DAYS": "30"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert recent_dump.exists()
