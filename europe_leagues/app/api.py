"""本地可部署WSGI API。身份映射由宿主注入；无匿名预测/任意URL抓取入口。"""
from collections import defaultdict, deque
from datetime import datetime, timedelta
import hashlib
import hmac
import json
import time
from threading import Lock
from urllib.parse import parse_qs
from uuid import uuid4

from domain.constants import SOT_BACKED_LEAGUE_CODES
from domain.prediction_evidence import BEIJING
from domain.publication import public_prediction
from storage.revisions import RevisionRepository, RevisionConflict
from storage.run_dag import RunDAG


class PredictionAPI:
    def __init__(self, base_dir, *, token_roles, predictor, publisher, per_minute=30):
        self.records = RevisionRepository(base_dir)
        self.dag = RunDAG(base_dir)
        self.token_roles = dict(token_roles)  # 仅保存令牌SHA256，不存明文。
        self.predictor = predictor
        self.publisher = publisher
        self.per_minute = per_minute
        self.requests = defaultdict(deque)
        self.rate_lock = Lock()
        self.predict_lock = Lock()

    def __call__(self, environ, start_response):
        def respond(code, value, headers=None):
            start_response(f"{code} " + {
                200: "OK", 202: "Accepted", 401: "Unauthorized", 403: "Forbidden",
                404: "Not Found", 409: "Conflict", 422: "Unprocessable Entity",
                429: "Too Many Requests", 503: "Service Unavailable"}[code],
                [("Content-Type", "application/json; charset=utf-8"), *(headers or [])])
            return [json.dumps(value, ensure_ascii=False, allow_nan=False).encode()]

        authorization = environ.get("HTTP_AUTHORIZATION", "")
        token_hash = hashlib.sha256(authorization[7:].encode()).hexdigest() if authorization.startswith("Bearer ") else ""
        role = next((role for key, role in self.token_roles.items() if hmac.compare_digest(key, token_hash)), None)
        if role not in ("reader", "researcher", "operator"):
            return respond(401, {"error": "authentication_required"})
        with self.rate_lock:
            queue, clock = self.requests[token_hash], time.monotonic()
            while queue and queue[0] <= clock - 60:
                queue.popleft()
            limited = len(queue) >= self.per_minute
            if not limited:
                queue.append(clock)
        if limited:
            return respond(429, {"error": "rate_limit"}, [("Retry-After", "60")])
        method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "")
        try:
            if method == "GET" and path == "/v1/health":
                return respond(200, {"status": "ready", "schema_version": 1,
                                     "live_qualification": "requires_per_run_evidence_gates"})
            if method == "GET" and path.startswith("/v1/predictions/"):
                value = self.publisher.envelope(path.removeprefix("/v1/predictions/"))
                return respond(200 if value else 404, value or {"error": "not_found"})
            if method == "GET" and path.startswith("/v1/evidence/"):
                if role not in ("researcher", "operator"):
                    return respond(403, {"error": "research_role_required"})
                value = self.records.get(path.removeprefix("/v1/evidence/"))
                return respond(200 if value else 404, value or {"error": "not_found"})
            if method == "GET" and path == "/v1/events":
                after = int(environ.get("HTTP_LAST_EVENT_ID") or
                            parse_qs(environ.get("QUERY_STRING", "")).get("after", ["0"])[0])
                if after < 0:
                    raise ValueError("event_cursor_invalid")
                rows = self.records._read_rows(
                    "SELECT rowid,kind,record_id FROM revisions WHERE rowid>? AND kind IN "
                    "('dag_event','delivery_event','revocation') ORDER BY rowid LIMIT 100", (after,))
                start_response("200 OK", [("Content-Type", "text/event-stream; charset=utf-8"),
                                          ("Cache-Control", "no-cache")])
                # 有界流；断线后Last-Event-ID续接，不占用线程永久轮询。
                return [(f"id: {seq}\nevent: {kind}\ndata: " +
                         json.dumps({"record_id": record_id}) + "\n\n").encode()
                        for seq, kind, record_id in rows] or [b": connected\n\n"]
            if method == "POST" and path == "/v1/runs":
                if role != "operator":
                    return respond(403, {"error": "operator_role_required"})
                size = int(environ.get("CONTENT_LENGTH", "0"))
                if not 0 < size <= 65536:
                    raise ValueError("request_size_invalid")
                payload = json.loads(environ["wsgi.input"].read(size))
                fields = {"home_team", "away_team", "league", "date", "match_time"}
                if not isinstance(payload, dict) or set(payload) != fields or any(
                        not isinstance(value, str) or not 0 < len(value) <= 100 for value in payload.values()):
                    raise ValueError("request_schema_invalid")
                if payload["league"] not in SOT_BACKED_LEAGUE_CODES:
                    raise ValueError("league_not_supported")
                kickoff = datetime.fromisoformat(payload["date"] + "T" + payload["match_time"]).replace(tzinfo=BEIJING)
                now = datetime.now(BEIJING)
                if kickoff <= now:
                    raise ValueError("kickoff_already_passed")
                key = environ.get("HTTP_IDEMPOTENCY_KEY", "")
                if not key or len(key) > 200:
                    raise ValueError("idempotency_key_required")
                run_id = hashlib.sha256((token_hash + ":" + key).encode()).hexdigest()
                # 请求幂等校验先于任何抓取；首次时钟保存在请求账本。
                previous = self.records.history("api_request", run_id)
                as_of = previous[0]["payload"]["as_of"] if previous else now.isoformat()
                self.records.append("api_request", run_id, {"input": payload, "as_of": as_of},
                                    idempotency_key=key)
                deadline = min(kickoff, datetime.fromisoformat(as_of) + timedelta(minutes=6))
                self.dag.create(run_id=run_id, as_of=as_of, deadline=deadline.isoformat(),
                                inputs=payload, nodes={"predict": []})
                def predict(inputs, *, idempotency_key):
                    # 浏览器/遗留采集全局状态不支持并发；读取端点保持可并发。
                    with self.predict_lock:
                        # 排队时间计入首次请求期限；抢到锁后再次核验节点和持久执行权。
                        # 未知执行结果不自动重做预测，避免采集/写回副作用重复。
                        clock = datetime.now(BEIJING)
                        if clock >= deadline:
                            raise TimeoutError("api_execution_deadline_exceeded")
                        with self.records.transaction() as connection:
                            state = connection.execute(
                                "SELECT status,lease_until FROM dag_nodes WHERE run_id=? AND node='predict'",
                                (run_id,)).fetchone()
                            if (not state or state[0] != "RUNNING" or not state[1]
                                    or datetime.fromisoformat(state[1]) <= clock):
                                raise RevisionConflict("api_execution_ownership_lost")
                            connection.execute(
                                "CREATE TABLE IF NOT EXISTS api_execution_claims("
                                "idempotency_key TEXT PRIMARY KEY,claimed_at TEXT NOT NULL)")
                            claimed = connection.execute(
                                "INSERT OR IGNORE INTO api_execution_claims VALUES(?,?)",
                                (idempotency_key, clock.isoformat())).rowcount
                            if not claimed:
                                raise RevisionConflict("api_execution_already_claimed")
                        raw = self.predictor(inputs)
                    reference = self.records.append("api_prediction_source", run_id, raw,
                                                    idempotency_key=idempotency_key)
                    return {"source_record_id": reference["record_id"]}
                # 租约覆盖整个六分钟请求窗口，单次尝试禁止慢执行被接管后重跑。
                execution = self.dag.execute(
                    run_id, "predict", predict, lease_seconds=360, max_attempts=1)
                if execution.get("status") == "SUCCEEDED":
                    reference = execution["output"]["source_record_id"]
                    raw = self.records.get(reference)
                    publication = raw.get("publication_record") or {}
                    if publication.get("published"):
                        execution["output"] = self.publisher.envelope(publication["prediction_id"],
                                                                      record_id=publication["record_id"])
                    else:
                        execution["output"] = public_prediction(raw)
                return respond(202, {"run_id": run_id, **execution})
            return respond(404, {"error": "route_not_found"})
        except RevisionConflict:
            return respond(409, {"error": "idempotency_conflict"})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            return respond(422, {"error": "invalid_request"})
        except Exception:
            return respond(503, {"error": "domain_service_unavailable"})
