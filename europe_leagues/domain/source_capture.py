"""逐响应原文与本次首次观察入账；导入旧响应不能获得历史在线资格。"""
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository, RevisionConflict

_SCOPE = ContextVar("source_json_capture_scope", default=None)
PROVIDER_HOSTS = {"understat": {"understat.com"},
                  "sofascore": {"api.sofascore.com", "www.sofascore.com"},
                  "okooo": {"m.okooo.com"},
                  "dongqiudi": {"pc.dongqiudi.com"},
                  "wikidata": {"www.wikidata.org"}}


class _TeamPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nodes = {"tp-hero__name": [], "tp-hero__en": []}
        self.stack = []

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class", "").split()
        key = next((key for key in self.nodes if key in classes), None)
        if key:
            if tag != ("h1" if key == "tp-hero__name" else "p"):
                raise ValueError("source_team_dom_invalid")
            self.nodes[key].append([])
            self.stack.append((tag, key))

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data):
        if self.stack:
            self.nodes[self.stack[-1][1]][-1].append(data)


def _decode_team_page(raw, metadata, url):
    """解析固定 Nuxt 原生对象和 JSON 字面参数；绝不执行网页 JavaScript。"""
    expected = metadata["source_entity"].removeprefix("team:")
    if (metadata["provider"] != "dongqiudi" or url.hostname != "pc.dongqiudi.com"
            or not re.fullmatch(r"[1-9]\d*", expected) or url.path != "/team/" + expected):
        raise ValueError("source_team_endpoint_invalid")
    text = raw.decode("utf-8")
    wrappers = re.findall(
        r'window\.__NUXT__=\(function\(([^)]*)\)\{return .*?\}\((.*?)\)\);</script>',
        text, re.S)
    blocks = re.findall(r'teamInfo:\{([^{}]*)\}', text)
    if len(wrappers) != 1 or len(blocks) != 1:
        raise ValueError("source_team_native_ambiguous")
    parameters = wrappers[0][0].split(",")
    arguments = json.loads("[" + wrappers[0][1] + "]", parse_constant=_reject_json_constant)
    if len(parameters) != len(arguments) or len(set(parameters)) != len(parameters):
        raise ValueError("source_team_native_arguments_invalid")
    fields = {}
    # Restrict the entire object to primitive literals or known wrapper parameters.
    tokens = re.findall(r'([A-Za-z]\w*):("(?:[^"\\]|\\.)*"|[A-Za-z_$]\w*|\d+)(?:,|$)', blocks[0])
    rebuilt = ",".join(key + ":" + value for key, value in tokens)
    if rebuilt != blocks[0] or len({key for key, _ in tokens}) != len(tokens):
        raise ValueError("source_team_native_fields_invalid")
    bindings = dict(zip(parameters, arguments))
    for key, token in tokens:
        fields[key] = bindings[token] if token in bindings else json.loads(token)
    parser = _TeamPageParser()
    parser.feed(text)
    if any(len(nodes) != 1 for nodes in parser.nodes.values()):
        raise ValueError("source_team_dom_ambiguous")
    chinese = "".join(parser.nodes["tp-hero__name"][0]).strip()
    english = "".join(parser.nodes["tp-hero__en"][0]).strip()
    if (fields.get("id") != expected or type(fields.get("contentId")) is not int
            or str(fields["contentId"]) != expected or fields.get("sportType") != "soccer"
            or fields.get("name") != chinese or fields.get("englishName") != english
            or not re.search(r"[\u3400-\u9fff]", chinese)
            or not english or re.search(r"[\u3400-\u9fff]", english)):
        raise ValueError("source_team_native_binding_invalid")
    return {"schema": "dongqiudi_native_team_translation_v1",
            "team_id": expected, "chinese_name": chinese, "english_name": english,
            "sport": "soccer"}


class SourceAccessBlocked(RuntimeError):
    """访问阻断保留失败响应引用；同次采集不得换别名继续请求。"""
    def __init__(self, status, reference=None):
        super().__init__(f"sofascore_access_blocked:http_{status}")
        self.status = status
        self.source_reference = reference


class _NextDataParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active = False
        self.nodes = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.nodes.append([])
            self.active = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.nodes[-1].append(data)


def decode_source_document(raw, metadata):
    """固定 SSR 节点解析；返回值是派生文档，入账原文始终为 HTML 字节。"""
    url = urlsplit(metadata["source_url"])
    if metadata["provider"] == "wikidata":
        from domain.native_name_registry import decode_registry
        if metadata.get("document_format", "json") != "json":
            raise ValueError("native_name_registry_format_invalid")
        return decode_registry(raw, metadata)
    if metadata["provider"] == "okooo":
        from domain.okooo_native import decode
        return decode(raw, metadata)
    if metadata.get("document_format") == "dongqiudi_team_html":
        return _decode_team_page(raw, metadata, url)
    if metadata.get("document_format") == "sofascore_official_json":
        # Only data routes observed on the official website. This does not
        # authorize alternate hosts, arbitrary APIs or historical availability.
        match = re.fullmatch(r"/api/v1/event/([1-9]\d*)(/(lineups|statistics|incidents))?", url.path)
        schedule = re.fullmatch(
            r"/api/v1/unique-tournament/(17|8|23|35|34)/scheduled-events/(\d{4}-\d{2}-\d{2})", url.path)
        expected = ("event:" + match[1] + (":" + match[3] if match[3] else "")
                    if match else "tournament:" + schedule[1] + ":date:" + schedule[2]
                    if schedule else None)
        if (metadata["provider"] != "sofascore" or url.netloc != "www.sofascore.com"
                or url.scheme != "https" or url.query or url.fragment
                or expected is None or metadata["source_entity"] != expected):
            raise ValueError("source_official_endpoint_invalid")
        document = json.loads(raw, parse_constant=_reject_json_constant)
        if not isinstance(document, dict):
            raise ValueError("source_official_document_invalid")
        if match and not match[3] and (
                not isinstance(document.get("event"), dict)
                or type(document["event"].get("id")) is not int
                or str(document["event"]["id"]) != match[1]):
            raise ValueError("source_native_event_id_mismatch")
        if schedule and not isinstance(document.get("events"), list):
            raise ValueError("source_official_events_invalid")
        return document
    if metadata.get("document_format", "json") == "json":
        if metadata["provider"] == "dongqiudi":
            raise ValueError("source_document_endpoint_invalid")
        if metadata["provider"] == "sofascore" and url.hostname != "api.sofascore.com":
            raise ValueError("source_document_endpoint_invalid")
        return json.loads(raw, parse_constant=_reject_json_constant)
    if (metadata.get("document_format") != "sofascore_next_data_html"
            or metadata["provider"] != "sofascore" or url.hostname != "www.sofascore.com"
            or not re.fullmatch(r"/football/match/[a-z0-9-]+/[A-Za-z0-9]+/?", url.path)):
        raise ValueError("source_document_endpoint_invalid")
    parser = _NextDataParser()
    parser.feed(raw.decode("utf-8"))
    if len(parser.nodes) != 1:
        raise ValueError("source_native_script_ambiguous")
    document = json.loads("".join(parser.nodes[0]), parse_constant=_reject_json_constant)
    event = document["props"]["pageProps"]["event"]
    expected = metadata["source_entity"].removeprefix("event:")
    if not isinstance(event, dict) or type(event.get("id")) is not int or str(event["id"]) != expected:
        raise ValueError("source_native_event_id_mismatch")
    return document


def _reject_json_constant(value):
    raise ValueError("nonfinite_json")


@contextmanager
def source_capture_scope(base_dir, provider):
    state = {"base_dir": base_dir, "provider": provider, "references": []}
    token = _SCOPE.set(state)
    try:
        yield state
    finally:
        _SCOPE.reset(token)


def capture_json_response(response, *, base_dir, provider, source_url, entity, origin="network",
                          document_format="json"):
    """保存成功、HTTP失败和JSON失败响应；不得用resp.json的重编码取代原字节。"""
    now = datetime.now(timezone.utc).isoformat()
    url = urlsplit(source_url)
    if (provider not in PROVIDER_HOSTS or url.hostname not in PROVIDER_HOSTS[provider]
            or url.scheme != "https" or url.username or url.password):
        raise ValueError("source_endpoint_unqualified")
    body = response.content
    if not isinstance(body, bytes):
        raise ValueError("source_raw_bytes_required")
    try:
        text, codec = body.decode("utf-8"), "utf8"
    except UnicodeDecodeError:
        text, codec = base64.b64encode(body).decode("ascii"), "base64"
    value, error = None, None
    try:
        value = decode_source_document(body, {"provider": provider, "source_url": source_url,
            "source_entity": str(entity), "document_format": document_format})
        if not isinstance(value, (dict, list)):
            error = "json_container_required"
    except (ValueError, UnicodeError, KeyError, TypeError) as exc:
        error = str(exc) if provider == "okooo" and isinstance(exc, ValueError) else "json_parse_failed"
    status = response.status_code
    effective = urlsplit(response.url)
    endpoint_verified = (effective.scheme == "https" and effective.hostname in PROVIDER_HOSTS[provider]
                         and not effective.username and not effective.password
                         and effective.path == url.path)
    stored_url = url._replace(query="", fragment="").geturl()
    if provider == "okooo":
        from domain.okooo_native import endpoint
        try:
            _, _, stored_url = endpoint(source_url)
            endpoint_verified = endpoint_verified and endpoint(response.url)[2] == stored_url
        except ValueError:
            endpoint_verified = False
    success = status == 200 and error is None and endpoint_verified
    repository = RevisionRepository(base_dir)
    with repository.transaction() as connection:
        content = store_input_object(repository, text, connection=connection)
        reference = repository.append_in_transaction(connection, "source_response", provider + ":" + str(entity), {
            "schema_version": 1, "provider": provider,
            "source_url": stored_url,
            "source_entity": str(entity), "http_status": status, "body_object": content,
            "body_codec": codec, "raw_sha256": hashlib.sha256(body).hexdigest(),
            "document_format": document_format,
            "event_time": now, "first_seen_at": now, "available_at": now if success and origin == "network" else None,
            "source_published_at": None, "native_fact_time": None, "origin": origin,
            "verified": success and origin == "network",
            "endpoint_verified": endpoint_verified,
            "error": error or (None if endpoint_verified else "source_redirect_unqualified"),
            "qualification_scope": "observed_document_only_not_fixture_or_feature",
        })
    try:
        response.raise_for_status()
    except Exception as exc:
        exc.source_reference = reference
        raise
    if not success:
        failure = ValueError(error or ("source_redirect_unqualified" if not endpoint_verified
                                      else "source_http_status_invalid"))
        failure.source_reference = reference
        raise failure
    return value, reference


def capture_okooo_page(base_dir, source_url):
    """项目 Chrome 主文档入账；访问阻断后结束，不轮换 profile 或重试。"""
    from playwright.sync_api import sync_playwright
    from runtime.browser import resolve_chrome_path
    from domain.okooo_native import endpoint, FORMAT
    from okooo_mobile_access import mobile_context_options, random_mobile_profile, mobile_headers
    kind, entity, source_url = endpoint(source_url)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=resolve_chrome_path(), headless=True)
        try:
            profile = random_mobile_profile()
            context = browser.new_context(**mobile_context_options(profile))
            # 与既有移动采集入口保持同一套语言、缓存和站内来源请求头。
            # 配置在首次请求前固定；遇到安全拦截仍结束，不轮换或重试。
            context.set_extra_http_headers(mobile_headers(profile=profile))
            response = context.new_page().goto(source_url, wait_until="commit", timeout=20000)
            if response is None:
                raise ValueError("okooo_native_response_missing")

            class Response:
                content = response.body()
                status_code = response.status
                url = response.url

                def raise_for_status(self):
                    if self.status_code != 200:
                        raise ValueError("okooo_native_http_" + str(self.status_code))

            document, reference = capture_json_response(Response(), base_dir=base_dir,
                provider="okooo", source_url=source_url, entity=kind + ":" + entity,
                document_format=FORMAT)
            result = {"source_response": reference, "document": document}
            if kind == "schedule":
                from domain.native_source_facts import record_native_source_facts
                result["native_batch"] = record_native_source_facts(base_dir, reference)
            return result
        finally:
            browser.close()


def scoped_response_json(response, *, url, entity):
    state = _SCOPE.get()
    if state is None:
        if urlsplit(url).hostname == "api.sofascore.com" and response.status_code in (401, 403, 429):
            raise SourceAccessBlocked(response.status_code)
        response.raise_for_status()
        return response.json()
    try:
        value, reference = capture_json_response(
            response, base_dir=state["base_dir"], provider=state["provider"], source_url=url, entity=entity)
    except Exception as exc:
        reference = getattr(exc, "source_reference", None)
        if reference:
            state["references"].append(reference)
        if state["provider"] == "sofascore" and response.status_code in (401, 403, 429):
            raise SourceAccessBlocked(response.status_code, reference) from exc
        raise
    state["references"].append(reference)
    from domain.native_source_facts import record_native_source_facts
    record_native_source_facts(state["base_dir"], reference)
    return value


def capture_sofascore_event_page(base_dir, source_url, event_id):
    """用项目 Chrome for Testing 读取官网 SSR；不调用或绕过被拒绝的 API。"""
    from playwright.sync_api import sync_playwright
    from runtime.browser import resolve_chrome_path
    url = urlsplit(source_url)
    if (url.scheme != "https" or url.hostname != "www.sofascore.com"
            or url.username or url.password or not re.fullmatch(
                r"/football/match/[a-z0-9-]+/[A-Za-z0-9]+/?", url.path)
            or url.fragment != "id:" + str(event_id)
            or not re.fullmatch(r"[1-9]\d*", str(event_id))):
        raise ValueError("source_event_page_url_invalid")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=resolve_chrome_path(), headless=False)
        try:
            page = browser.new_page()
            response = page.goto(source_url, wait_until="commit", timeout=20000)
            if response is None:
                raise ValueError("source_event_page_response_missing")
            # Adapter preserves the exact main-document network response.
            class Response:
                content = response.body()
                status_code = response.status
                url = response.url

                def raise_for_status(self):
                    if self.status_code in (401, 403, 429):
                        raise SourceAccessBlocked(self.status_code)
                    if self.status_code != 200:
                        raise ValueError("source_event_page_http_invalid")

            _, reference = capture_json_response(Response(), base_dir=base_dir,
                provider="sofascore", source_url=source_url, entity="event:" + str(event_id),
                document_format="sofascore_next_data_html")
            from domain.native_source_facts import record_native_source_facts
            batch = record_native_source_facts(base_dir, reference)
            return {"source_response": reference, "native_batch": batch}
        finally:
            browser.close()


def capture_dongqiudi_team_page(base_dir, team_id):
    """本次 Chrome 主响应入账；仅授予翻译原文观察资格。"""
    from playwright.sync_api import sync_playwright
    from runtime.browser import resolve_chrome_path
    if not re.fullmatch(r"[1-9]\d*", str(team_id)):
        raise ValueError("source_team_id_invalid")
    source_url = "https://pc.dongqiudi.com/team/" + str(team_id)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=resolve_chrome_path(), headless=False)
        try:
            response = browser.new_page().goto(source_url, wait_until="commit", timeout=20000)
            if response is None:
                raise ValueError("source_team_page_response_missing")

            class Response:
                content = response.body()
                status_code = response.status
                url = response.url

                def raise_for_status(self):
                    if self.status_code != 200:
                        raise ValueError("source_team_page_http_" + str(self.status_code))

            document, reference = capture_json_response(Response(), base_dir=base_dir,
                provider="dongqiudi", source_url=source_url, entity="team:" + str(team_id),
                document_format="dongqiudi_team_html")
            return {"source_response": reference, "translation": document}
        finally:
            browser.close()


def capture_wikidata_name_entity(base_dir, entity_id):
    """固定实体端点，本次项目 Chrome 原始 JSON 响应入账。"""
    from playwright.sync_api import sync_playwright
    from runtime.browser import resolve_chrome_path
    if not re.fullmatch(r"Q[1-9]\d*", str(entity_id)):
        raise ValueError("native_name_registry_entity_invalid")
    source_url = "https://www.wikidata.org/wiki/Special:EntityData/" + entity_id + ".json"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=resolve_chrome_path(), headless=False)
        try:
            response = browser.new_page().goto(source_url, wait_until="commit", timeout=20000)
            if response is None:
                raise ValueError("native_name_registry_response_missing")

            class Response:
                content = response.body()
                status_code = response.status
                url = response.url

                def raise_for_status(self):
                    if self.status_code != 200:
                        raise ValueError("native_name_registry_http_" + str(self.status_code))

            document, reference = capture_json_response(Response(), base_dir=base_dir,
                provider="wikidata", source_url=source_url, entity="name:" + entity_id)
            return {"source_response": reference, "document": document}
        finally:
            browser.close()


def load_source_response(repository, reference):
    item = repository.get_record(reference.get("record_id"))
    if not item or item["kind"] != "source_response" or item["payload_hash"] != reference.get("payload_hash"):
        raise RevisionConflict("source_response_binding_invalid")
    payload = item["payload"]
    text = load_input_object(repository, payload["body_object"])
    raw = text.encode("utf-8") if payload["body_codec"] == "utf8" else base64.b64decode(text, validate=True)
    if hashlib.sha256(raw).hexdigest() != payload["raw_sha256"]:
        raise RevisionConflict("source_response_raw_hash_invalid")
    return raw, payload


def record_file_read_package(repository, provenance):
    """把实际读取的字节固化；旧文件的可用时间未知，不能生成历史在线事实。"""
    from pathlib import Path
    from storage.frozen_inputs import read_bytes
    now = datetime.now(timezone.utc).isoformat()
    root = Path(repository.base_dir).resolve() if hasattr(repository, "base_dir") else None
    # Repository暴露path；路径位于<root>/.okooo-scraper/runtime/v2_records.sqlite3。
    if root is None:
        root = repository.path.resolve().parent.parent.parent
    refs, errors = [], list(provenance.get("read_gaps") or [])
    for name, observed in sorted((provenance.get("file_inputs") or {}).items()):
        try:
            path = Path(name).resolve()
            if (not path.is_relative_to(root)
                    or any(token in path.name.lower() for token in ("credential", "secret", "token", "password"))):
                raise ValueError("observed_input_scope_unqualified")
            raw = read_bytes(path)
            if (hashlib.sha256(raw).hexdigest() != observed["sha256"]
                    or len(raw) != observed["byte_length"]):
                raise ValueError("observed_input_changed_before_binding")
            try:
                text, codec = raw.decode("utf-8"), "utf8"
            except UnicodeDecodeError:
                text, codec = base64.b64encode(raw).decode("ascii"), "base64"
            with repository.transaction() as connection:
                content = store_input_object(repository, text, connection=connection)
                reference = repository.append_in_transaction(connection, "feature_input_observation",
                    str(path.relative_to(root)), {
                        "body_object": content, "body_codec": codec, "raw_sha256": observed["sha256"],
                        "byte_length": len(raw), "event_time": now, "first_seen_at": now,
                        "available_at": None, "verified": False, "source_published_at": None,
                        "origin": "legacy_file_observation", "qualification_scope": "observed_bytes_only"})
            refs.append(reference)
        except (ValueError, KeyError, TypeError, OSError):
            errors.append("observed_input_binding_failed")
    return {"references": refs, "complete": bool(refs) and not errors, "errors": sorted(set(errors)),
            "native_availability_verified": False}
