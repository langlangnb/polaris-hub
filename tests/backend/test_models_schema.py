from pathlib import Path


def test_pool_weight_migration_contains_dispatch_weight_fields() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "backend"
        / "alembic"
        / "versions"
        / "0004_add_pool_dispatch_weights.py"
    )
    content = path.read_text(encoding="utf-8")
    assert "dispatch_score" in content
    assert "dispatch_weight" in content
    assert "manual_weight_bias" in content
    assert "is_weight_override_enabled" in content
    assert "speed_weight" in content
    assert "stability_weight" in content
    assert "capacity_weight" in content
    assert "cost_weight" in content
    assert "priority_weight" in content
    assert "maturity_weight" in content


def test_pool_route_and_schema_use_default_policy_contract() -> None:
    project_root = Path(__file__).resolve().parents[2]
    route_content = (project_root / "backend" / "app" / "api" / "routes" / "pool.py").read_text(
        encoding="utf-8"
    )
    schema_content = (project_root / "backend" / "app" / "schemas" / "pool.py").read_text(
        encoding="utf-8"
    )
    assert '"default_policy"' in route_content
    assert "PoolDispatchPolicyConfigOut" in route_content
    assert "default_policy: PoolDispatchPolicyConfigBase | None = None" in schema_content
    assert "default_policy: PoolDispatchPolicyConfigUpdate | None = None" in schema_content
    assert "default_policy: PoolDispatchPolicyConfigOut | None = None" in schema_content
    assert "dispatch_score: float | None = None" in schema_content
    assert "dispatch_weight: float = 0" in schema_content


def test_migration_file_exists() -> None:
    path = Path(__file__).resolve().parents[2] / "backend" / "alembic" / "versions" / "0001_initial_schema.py"
    assert path.exists()


def test_balance_cache_migration_file_exists() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "backend"
        / "alembic"
        / "versions"
        / "0002_persist_source_balance_cache.py"
    )
    assert path.exists()


def test_pool_dispatch_migration_file_exists() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "backend"
        / "alembic"
        / "versions"
        / "0003_add_pool_dispatch_tables.py"
    )
    assert path.exists()


def test_pool_dispatch_weight_migration_file_exists() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "backend"
        / "alembic"
        / "versions"
        / "0004_add_pool_dispatch_weights.py"
    )
    assert path.exists()
