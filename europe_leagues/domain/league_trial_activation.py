"""自动候选交付的独立启用与只读健康检查，不重训或授予生产资格。"""
from datetime import datetime
from pathlib import Path

from domain import league_trial_delivery as trial
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest


def current_routes(base_dir, league, clock):
    """核对全部已选模型；大小球专项联赛必须具备独立路由。"""
    routes = {}
    for name, runtime in (("direction", trial.market), ("score", trial.score),
                          ("totals", trial.totals), ("clean_shot", trial.clean_shot)):
        linked = runtime.selected_route(base_dir, league)
        required = name in ("direction", "score") or (
            name == "totals" and league in trial.totals.ARMS)
        if required and not linked:
            raise ValueError("trial_" + name + "_route_missing")
        if linked:
            runtime.resolve_route(base_dir, linked, league, clock.isoformat())
        routes[name + "_route"] = linked
    return routes


def status(base_dir, *, now=None, league=None):
    """重读授权、文件指纹和当前路由；失败不隐藏为生产验收待完成。"""
    clock = now or datetime.now(BEIJING)
    if clock.tzinfo is None:
        clock = clock.replace(tzinfo=BEIJING)
    repository = RevisionRepository(base_dir)
    leagues = {}
    for code in ([league] if league else trial.score.ROUTES):
        item = {"authorized": False, "delivery_ready": False, "production_qualified": False}
        leagues[code] = item
        try:
            if code not in trial.score.ROUTES:
                raise ValueError("trial_league_unsupported")
            rows = repository.history("league_trial_delivery_route", code)
            if not rows:
                raise ValueError("trial_authorization_missing")
            row = rows[-1]
            auth = row["payload"]
            item["authorization"] = trial.score.reference(row)
            item["effective_at"] = auth.get("effective_at")
            if (digest(auth) != row["payload_hash"] or auth.get("schema") != trial.SCHEMA
                    or auth.get("league") != code or auth.get("authorized") is not True
                    or auth.get("production_qualified") is not False):
                raise ValueError("trial_authorization_invalid")
            if parse_time(auth["effective_at"]) > clock:
                raise ValueError("trial_authorization_not_effective")
            item["authorized"] = True
            dependencies = auth["dependencies"]
            delivery_path = str(Path(trial.__file__))
            if dependencies.get(delivery_path) != trial.score.sha(delivery_path):
                raise ValueError("trial_delivery_dependency_changed")
            for path, expected in dependencies.items():
                if trial.score.sha(path) != expected:
                    raise ValueError("trial_delivery_dependency_changed:" + path)
            routes = current_routes(base_dir, code, clock)
            for name, linked in routes.items():
                if auth.get(name) != linked:
                    raise ValueError("trial_" + name.removesuffix("_route") + "_route_superseded")
            item.update(delivery_ready=True, routes=routes,
                        joint_projection_policy=auth.get("joint_projection_policy"))
        except (ValueError, TypeError, KeyError, OSError) as exc:
            item["error"] = str(exc)
    return {"checked_at": clock.isoformat(),
            "status": "READY" if all(i["delivery_ready"] for i in leagues.values()) else "BLOCKED",
            "production_qualified": False, "leagues": leagues}


def enable(base_dir):
    """复用已选模型，先全量核验，再登记现有用户授权并复读。"""
    clock = datetime.now(BEIJING)
    for league in trial.score.ROUTES:
        current_routes(base_dir, league, clock)
    references = trial.enable(base_dir)
    result = status(base_dir)
    return {**result, "trial_delivery": references}
