from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Iterable, Sequence
from uuid import uuid4

from europe_gas_pipeline.analytics import build_storage_analytics
from europe_gas_pipeline.balance import build_eu_balance
from europe_gas_pipeline.china_gas import (
    build_china_gas_flows_monthly,
    build_china_gas_hub_summary,
    build_china_gas_infrastructure_summary,
)
from europe_gas_pipeline.config import load_config, resolve_path
from europe_gas_pipeline.consolidate import build_consolidated_gas_database
from europe_gas_pipeline.country_storage import build_country_storage_ytd_targets
from europe_gas_pipeline.data_quality import build_data_quality_report
from europe_gas_pipeline.demand import build_demand_features
from europe_gas_pipeline.global_lng_terminals import build_global_lng_terminal_summary
from europe_gas_pipeline.io import read_csv, write_csv
from europe_gas_pipeline.operational_forecast import build_eu_operational_forecast
from europe_gas_pipeline.price_context import build_market_price_context
from europe_gas_pipeline.refill_pace import build_eu_refill_pace
from europe_gas_pipeline.regional_balance import build_regional_gas_balance
from europe_gas_pipeline.storage_outlook import build_storage_outlook
from europe_gas_pipeline.us_production import build_us_production_projection
from europe_gas_pipeline.us_storage import build_us_storage_focus


NodeAction = Callable[["RefreshPaths"], Sequence[dict[str, Any]] | None]

RUN_FIELDS = [
    "run_id",
    "target",
    "status",
    "started_at_utc",
    "ended_at_utc",
    "duration_seconds",
    "node_count",
    "failed_node",
    "error",
]
NODE_RUN_FIELDS = [
    "run_id",
    "node",
    "status",
    "started_at_utc",
    "ended_at_utc",
    "duration_seconds",
    "row_count",
    "outputs",
    "error",
]


@dataclass(frozen=True)
class RefreshPaths:
    config_path: Path
    config: dict[str, Any]
    raw_dir: Path
    processed_dir: Path

    @classmethod
    def from_config(cls, config_path: str | Path) -> "RefreshPaths":
        resolved = Path(config_path).resolve()
        config = load_config(resolved)
        raw_dir = resolve_path(resolved, config["paths"]["raw_dir"])
        processed_dir = resolve_path(resolved, config["paths"]["processed_dir"])
        raw_dir.mkdir(parents=True, exist_ok=True)
        processed_dir.mkdir(parents=True, exist_ok=True)
        return cls(resolved, config, raw_dir, processed_dir)


@dataclass(frozen=True)
class RefreshNode:
    name: str
    depends_on: tuple[str, ...]
    outputs: tuple[str, ...]
    action: NodeAction
    description: str = ""


@dataclass(frozen=True)
class RefreshNodeResult:
    name: str
    status: str
    row_count: int | None
    outputs: tuple[str, ...]
    started_at_utc: str
    ended_at_utc: str
    duration_seconds: float
    error: str = ""


@dataclass(frozen=True)
class RefreshRunResult:
    run_id: str
    target: str
    status: str
    node_results: tuple[RefreshNodeResult, ...]
    started_at_utc: str
    ended_at_utc: str
    duration_seconds: float
    failed_node: str = ""
    error: str = ""


class RefreshNodeError(RuntimeError):
    def __init__(self, node: str, original: BaseException, result: RefreshNodeResult | None = None):
        super().__init__(f"Refresh node failed: {node}: {original}")
        self.node = node
        self.original = original
        self.result = result


class RefreshDag:
    def __init__(self, nodes: dict[str, RefreshNode], aliases: dict[str, tuple[str, ...]] | None = None):
        self.nodes = nodes
        self.aliases = aliases or {}

    def resolve(self, targets: Iterable[str]) -> list[RefreshNode]:
        ordered: list[RefreshNode] = []
        seen: set[str] = set()
        visiting: set[str] = set()
        for target in targets:
            for node_name in self.aliases.get(target, (target,)):
                self._visit(node_name, ordered, seen, visiting)
        return ordered

    def run(self, targets: Iterable[str], config_path: str | Path) -> RefreshRunResult:
        target_label = ",".join(targets)
        paths = RefreshPaths.from_config(config_path)
        run_id = str(uuid4())
        run_started = _now()
        start_counter = perf_counter()
        node_results: list[RefreshNodeResult] = []
        status = "success"
        failed_node = ""
        error = ""
        nodes = self.resolve(target_label.split(",") if target_label else [])

        try:
            for node in nodes:
                result = self._run_node(node, paths, run_id)
                node_results.append(result)
        except RefreshNodeError as exc:
            status = "failed"
            failed_node = exc.node
            error = str(exc.original)
            if exc.result is not None:
                node_results.append(exc.result)
            raise
        finally:
            run_ended = _now()
            run_result = RefreshRunResult(
                run_id=run_id,
                target=target_label,
                status=status,
                node_results=tuple(node_results),
                started_at_utc=run_started,
                ended_at_utc=run_ended,
                duration_seconds=_elapsed(start_counter),
                failed_node=failed_node,
                error=error,
            )
            _append_run_metadata(paths.processed_dir, run_result)
        return RefreshRunResult(
            run_id=run_id,
            target=target_label,
            status=status,
            node_results=tuple(node_results),
            started_at_utc=run_started,
            ended_at_utc=_now(),
            duration_seconds=_elapsed(start_counter),
        )

    def _visit(self, node_name: str, ordered: list[RefreshNode], seen: set[str], visiting: set[str]) -> None:
        if node_name in seen:
            return
        if node_name in visiting:
            raise ValueError(f"Cycle detected in refresh DAG at node: {node_name}")
        node = self.nodes.get(node_name)
        if node is None:
            raise KeyError(f"Unknown refresh DAG node or alias: {node_name}")
        visiting.add(node_name)
        for dependency in node.depends_on:
            self._visit(dependency, ordered, seen, visiting)
        visiting.remove(node_name)
        seen.add(node_name)
        ordered.append(node)

    def _run_node(self, node: RefreshNode, paths: RefreshPaths, run_id: str) -> RefreshNodeResult:
        started = _now()
        start_counter = perf_counter()
        backups = _backup_outputs(paths.processed_dir, node.outputs)
        row_count: int | None = None
        try:
            rows = node.action(paths)
            if rows is not None:
                row_count = len(rows)
            _discard_backups(backups)
            result = RefreshNodeResult(
                name=node.name,
                status="success",
                row_count=row_count,
                outputs=node.outputs,
                started_at_utc=started,
                ended_at_utc=_now(),
                duration_seconds=_elapsed(start_counter),
            )
            _append_node_metadata(paths.processed_dir, run_id, result)
            return result
        except BaseException as exc:
            _restore_outputs(paths.processed_dir, node.outputs, backups)
            result = RefreshNodeResult(
                name=node.name,
                status="failed",
                row_count=row_count,
                outputs=node.outputs,
                started_at_utc=started,
                ended_at_utc=_now(),
                duration_seconds=_elapsed(start_counter),
                error=str(exc),
            )
            _append_node_metadata(paths.processed_dir, run_id, result)
            raise RefreshNodeError(node.name, exc, result) from exc


def build_default_refresh_dag() -> RefreshDag:
    nodes = {
        "storage_analytics": RefreshNode(
            "storage_analytics",
            (),
            ("agsi_storage_analytics.csv",),
            _build_storage_analytics,
            "EU storage seasonal analytics and trading labels.",
        ),
        "eu_balance": RefreshNode(
            "eu_balance",
            (),
            ("eu_gas_balance_daily.csv",),
            lambda paths: build_eu_balance(paths.raw_dir, paths.processed_dir),
            "EU daily storage/LNG/pipeline balance.",
        ),
        "regional_balance": RefreshNode(
            "regional_balance",
            ("eu_balance", "us_storage", "us_production", "china_gas_flows"),
            ("regional_gas_balance_monthly.csv",),
            lambda paths: build_regional_gas_balance(paths.raw_dir, paths.processed_dir),
            "EU/US/China monthly gas balance proxy.",
        ),
        "demand_features": RefreshNode(
            "demand_features",
            ("eu_balance",),
            ("eu_demand_features_daily.csv",),
            _build_demand_features,
            "EU weather and demand residual features.",
        ),
        "storage_outlook": RefreshNode(
            "storage_outlook",
            (),
            ("storage_outlook_daily.csv",),
            lambda paths: build_storage_outlook(paths.raw_dir, paths.processed_dir),
            "EU seasonal storage outlook.",
        ),
        "refill_pace": RefreshNode(
            "refill_pace",
            (),
            ("eu_refill_pace_daily.csv",),
            lambda paths: build_eu_refill_pace(paths.raw_dir, paths.processed_dir),
            "EU injection pace versus target requirements.",
        ),
        "operational_forecast": RefreshNode(
            "operational_forecast",
            ("eu_balance",),
            ("eu_operational_storage_forecast_daily.csv",),
            lambda paths: build_eu_operational_forecast(paths.raw_dir, paths.processed_dir),
            "EU short-term operational storage forecast.",
        ),
        "country_storage_targets": RefreshNode(
            "country_storage_targets",
            (),
            ("country_storage_ytd_targets.csv",),
            lambda paths: build_country_storage_ytd_targets(paths.raw_dir, paths.processed_dir),
            "Country storage target gaps and refill risk.",
        ),
        "us_storage": RefreshNode(
            "us_storage",
            (),
            ("us_storage_weekly.csv",),
            lambda paths: build_us_storage_focus(paths.raw_dir, paths.processed_dir),
            "US weekly storage focus dataset.",
        ),
        "us_production": RefreshNode(
            "us_production",
            (),
            ("us_production_projection_monthly.csv",),
            lambda paths: build_us_production_projection(paths.raw_dir, paths.processed_dir),
            "US production actual/projection dataset.",
        ),
        "price_context": RefreshNode(
            "price_context",
            (),
            ("gas_price_context_daily.csv",),
            lambda paths: build_market_price_context(paths.raw_dir, paths.processed_dir),
            "Gas price outright and spread context.",
        ),
        "global_lng_terminals": RefreshNode(
            "global_lng_terminals",
            (),
            ("global_lng_terminal_country_summary.csv",),
            lambda paths: build_global_lng_terminal_summary(paths.raw_dir, paths.processed_dir),
            "Global liquefaction/regas terminal country summary.",
        ),
        "china_gas_infrastructure": RefreshNode(
            "china_gas_infrastructure",
            (),
            ("china_gas_infrastructure_summary.csv",),
            lambda paths: build_china_gas_infrastructure_summary(paths.raw_dir, paths.processed_dir),
            "China gas infrastructure summary.",
        ),
        "china_gas_flows": RefreshNode(
            "china_gas_flows",
            (),
            ("china_gas_flows_monthly.csv",),
            lambda paths: build_china_gas_flows_monthly(paths.raw_dir, paths.processed_dir),
            "China monthly gas flow summary.",
        ),
        "china_gas_hubs": RefreshNode(
            "china_gas_hubs",
            ("china_gas_infrastructure",),
            ("china_gas_hub_summary.csv",),
            lambda paths: build_china_gas_hub_summary(paths.processed_dir),
            "China gas hub summary.",
        ),
        "consolidated": RefreshNode(
            "consolidated",
            ("storage_analytics", "us_storage", "us_production", "china_gas_flows"),
            ("consolidated_gas_database.csv", "consolidated_gas_database.sqlite"),
            lambda paths: build_consolidated_gas_database(paths.raw_dir, paths.processed_dir),
            "Consolidated analyst database.",
        ),
        "data_quality": RefreshNode(
            "data_quality",
            (),
            ("data_quality_report.csv",),
            lambda paths: build_data_quality_report(paths.raw_dir, paths.processed_dir),
            "Raw and processed source freshness and quality report.",
        ),
    }
    aliases = {
        "global_storage": ("storage_analytics", "storage_outlook", "consolidated", "data_quality"),
        "storage_to_price_risk": ("storage_analytics", "refill_pace", "country_storage_targets", "price_context", "data_quality"),
        "regional_balance": ("regional_balance", "data_quality"),
        "eu_forward_balance": ("eu_balance", "operational_forecast", "regional_balance", "data_quality"),
        "eu_storage": ("storage_analytics", "eu_balance", "demand_features", "country_storage_targets", "regional_balance", "data_quality"),
        "us_storage_production": ("us_storage", "us_production", "regional_balance", "data_quality"),
        "eu_refill_pace": ("storage_analytics", "refill_pace", "storage_outlook", "data_quality"),
        "price_context": ("price_context", "data_quality"),
        "global_lng_terminals": ("global_lng_terminals", "data_quality"),
        "china_gas": ("china_gas_infrastructure", "china_gas_flows", "china_gas_hubs", "regional_balance", "data_quality"),
        "trading_signal_monitor": (
            "storage_analytics",
            "refill_pace",
            "country_storage_targets",
            "storage_outlook",
            "price_context",
            "data_quality",
        ),
        "data_quality": ("data_quality",),
        "all": (
            "storage_analytics",
            "eu_balance",
            "demand_features",
            "storage_outlook",
            "refill_pace",
            "operational_forecast",
            "country_storage_targets",
            "us_storage",
            "us_production",
            "price_context",
            "global_lng_terminals",
            "china_gas_infrastructure",
            "china_gas_flows",
            "china_gas_hubs",
            "regional_balance",
            "consolidated",
            "data_quality",
        ),
    }
    return RefreshDag(nodes, aliases)


def _build_storage_analytics(paths: RefreshPaths) -> list[dict[str, Any]]:
    seasonal_years = int(paths.config.get("analytics", {}).get("seasonal_years", 5))
    return build_storage_analytics(
        paths.raw_dir / "agsi_storage_daily.csv",
        paths.processed_dir / "agsi_storage_analytics.csv",
        seasonal_years=seasonal_years,
    )


def _build_demand_features(paths: RefreshPaths) -> list[dict[str, Any]]:
    weather_path = paths.processed_dir / "weather_daily.csv"
    if not weather_path.exists():
        weather_path = None
    return build_demand_features(
        paths.processed_dir / "eu_gas_balance_daily.csv",
        weather_path,
        paths.processed_dir / "eu_demand_features_daily.csv",
    )


def _backup_outputs(processed_dir: Path, outputs: Sequence[str]) -> dict[str, Path]:
    backups: dict[str, Path] = {}
    for output in outputs:
        output_path = processed_dir / output
        if not output_path.exists():
            continue
        backup_path = output_path.with_name(f".{output_path.name}.{uuid4().hex}.bak")
        output_path.replace(backup_path)
        backups[output] = backup_path
    return backups


def _discard_backups(backups: dict[str, Path]) -> None:
    for backup in backups.values():
        if backup.exists():
            backup.unlink()


def _restore_outputs(processed_dir: Path, outputs: Sequence[str], backups: dict[str, Path]) -> None:
    for output in outputs:
        output_path = processed_dir / output
        if output_path.exists():
            output_path.unlink()
        backup_path = backups.get(output)
        if backup_path and backup_path.exists():
            backup_path.replace(output_path)


def _append_run_metadata(processed_dir: Path, result: RefreshRunResult) -> None:
    path = processed_dir / "refresh_runs.csv"
    rows = read_csv(path) if path.exists() else []
    rows.append(
        {
            "run_id": result.run_id,
            "target": result.target,
            "status": result.status,
            "started_at_utc": result.started_at_utc,
            "ended_at_utc": result.ended_at_utc,
            "duration_seconds": f"{result.duration_seconds:.3f}",
            "node_count": len(result.node_results),
            "failed_node": result.failed_node,
            "error": result.error,
        }
    )
    write_csv(path, rows, RUN_FIELDS)


def _append_node_metadata(processed_dir: Path, run_id: str, result: RefreshNodeResult) -> None:
    path = processed_dir / "refresh_node_runs.csv"
    rows = read_csv(path) if path.exists() else []
    rows.append(
        {
            "run_id": run_id,
            "node": result.name,
            "status": result.status,
            "started_at_utc": result.started_at_utc,
            "ended_at_utc": result.ended_at_utc,
            "duration_seconds": f"{result.duration_seconds:.3f}",
            "row_count": "" if result.row_count is None else result.row_count,
            "outputs": ",".join(result.outputs),
            "error": result.error,
        }
    )
    write_csv(path, rows, NODE_RUN_FIELDS)


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _elapsed(start_counter: float) -> float:
    return round(perf_counter() - start_counter, 6)
