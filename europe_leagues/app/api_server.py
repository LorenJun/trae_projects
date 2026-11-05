"""本地API启动适配；令牌散列与角色由环境注入，默认只监听回环地址。"""
import argparse
import json
import os
from pathlib import Path
import re
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from app.api import PredictionAPI
from domain.publisher import Publisher


class LocalThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def application(base_dir, token_roles):
    if (not isinstance(token_roles, dict) or not token_roles
            or any(not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key)
                   or role not in ("reader", "researcher", "operator")
                   for key, role in token_roles.items())):
        raise ValueError("api_hashed_role_configuration_required")
    def predict(inputs):
        from domain.predictor import DomainPredictor
        return DomainPredictor(base_dir=str(base_dir)).predict_match(
            home_team=inputs["home_team"], away_team=inputs["away_team"],
            league_code=inputs["league"], match_date=inputs["date"],
            match_time=inputs["match_time"], force_refresh_odds=True,
            okooo_driver="local-chrome", persist=True)
    return PredictionAPI(base_dir, token_roles=token_roles, predictor=predict,
                         publisher=Publisher(base_dir))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--base-dir", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port_out_of_range")
    roles = json.loads(os.environ.get("PREDICTION_API_TOKEN_ROLES", "{}"))
    app = application(args.base_dir, roles)
    with make_server("127.0.0.1", args.port, app, server_class=LocalThreadingServer) as server:
        print(f"API listening on http://127.0.0.1:{args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
