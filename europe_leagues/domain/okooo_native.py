"""澳客移动端固定 SSR 原文解析；日期、相对时间及全场比分不冒充精确事实。"""
from datetime import datetime, timezone
from html.parser import HTMLParser
import re
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

FORMAT = "okooo_mobile_html"
COMPETITION_NAMES = {"premier_league": "英超", "la_liga": "西甲",
                     "serie_a": "意甲", "bundesliga": "德甲", "ligue_1": "法甲"}
# 2026-10-30 五联赛官网原文复读；保留既有1/4布局兼容，不跨联赛借用新编号。
ROUND_LAYOUT_IDS = {"17": {"1", "4"}, "8": {"1", "4", "36"},
                    "23": {"1", "4", "33"}, "35": {"1", "4", "42"}, "34": {"1", "4"}}
NATIVE_COMPETITIONS = {"17": "英超", "8": "西甲", "23": "意甲", "35": "德甲", "34": "法甲"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
         "meta", "param", "source", "track", "wbr"}


class _Node:
    def __init__(self, tag="", attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def text(self):
        return "".join(child.text() if isinstance(child, _Node) else child
                       for child in self.children).strip()

    def nodes(self, *, tag=None, cls=None, direct=False):
        result = []
        for child in self.children:
            if isinstance(child, _Node):
                if (tag is None or child.tag == tag) and (
                        cls is None or cls in child.attrs.get("class", "").split()):
                    result.append(child)
                if not direct:
                    result += child.nodes(tag=tag, cls=cls)
        return result


class _DOM(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = _Node()
        self.stack = [self.root]
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _one(nodes):
    if len(nodes) != 1:
        raise ValueError("okooo_native_dom_ambiguous")
    return nodes[0]


def endpoint(url):
    """仅保留有业务语义的 MatchID；不允许重复键、错实体或未知查询参数。"""
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname != "m.okooo.com"
            or parts.netloc != "m.okooo.com" or parts.fragment):
        raise ValueError("okooo_native_endpoint_invalid")
    query = parse_qsl(parts.query, keep_blank_values=True)
    if len({key for key, _ in query}) != len(query) or any(
            key not in {"MatchID", "from"} for key, _ in query):
        raise ValueError("okooo_native_query_invalid")
    args = dict(query)
    if parts.path == "/match/history.php":
        event = args.get("MatchID", "")
        if not re.fullmatch(r"[1-9]\d*", event):
            raise ValueError("okooo_native_match_id_invalid")
        return "match", event, parts._replace(query="MatchID=" + event).geturl()
    if args:
        raise ValueError("okooo_native_query_invalid")
    match = re.fullmatch(r"/team/f([1-9]\d*)/", parts.path)
    if match:
        return "team", match[1], parts.geturl()
    match = re.fullmatch(r"/saishi/([1-9]\d*)(?:-\d{4}-\d{2})?/", parts.path)
    if match:
        return "schedule", match[1], parts.geturl()
    raise ValueError("okooo_native_endpoint_invalid")


def _team(anchor):
    path = anchor.attrs.get("href", "").strip()
    match = re.fullmatch(r"/team/f([1-9]\d*)/", path)
    name = anchor.text()
    if not match or not name:
        raise ValueError("okooo_native_team_invalid")
    return {"team_id": match[1], "source_name": name}


def decode(raw, metadata):
    kind, entity, _ = endpoint(metadata["source_url"])
    if (metadata["provider"] != "okooo" or metadata.get("document_format") != FORMAT
            or metadata["source_entity"] != kind + ":" + entity):
        raise ValueError("okooo_native_entity_invalid")
    text = raw.decode("utf-8")
    root = _DOM(text).root
    if kind == "team":
        panel = _one(root.nodes(cls="name-panel"))
        left = _one(panel.nodes(cls="panel-left"))
        title = _one(left.nodes(cls="title", direct=True))
        divs = left.nodes(tag="div", direct=True)
        if len(divs) < 2 or divs[0] is not title:
            raise ValueError("okooo_native_team_names_invalid")
        chinese, english = title.text(), divs[1].text()
        logo = _one(_one(panel.nodes(cls="panel-right")).nodes(tag="img"))
        if (not re.fullmatch(r"https://imgv1\.okoooimg\.com/Upload/Team/soccer/" +
                            re.escape(entity) + r"\.png", logo.attrs.get("src", ""))
                or not re.search(r"[\u3400-\u9fff]", chinese) or not english
                or re.search(r"[\u3400-\u9fff]", english)):
            raise ValueError("okooo_native_team_binding_invalid")
        return {"schema": "okooo_native_team_translation_v1", "team_id": entity,
                "chinese_name": chinese, "english_name": english, "sport": "soccer"}
    if kind == "match":
        header = _one(root.nodes(cls="match-nav-content"))
        teams = header.nodes(tag="a")
        if len(teams) != 2:
            raise ValueError("okooo_native_match_teams_invalid")
        tab = _one(root.nodes(cls="tab-row"))
        active = _one(tab.nodes(tag="a", cls="active"))
        if endpoint("https://m.okooo.com" + active.attrs.get("href", "").strip())[:2] != (kind, entity):
            raise ValueError("okooo_native_match_id_conflict")
        statuses = re.findall(r'\bvar\s+matchStatusGlobal\s*=\s*["\'](-?\d+)["\']\s*;', text)
        if len(statuses) != 1 or statuses[0] not in {"-1", "1"}:
            raise ValueError("okooo_native_match_status_unqualified")
        return {"schema": "okooo_native_match_header_v1", "id": entity,
                "teams": dict(zip(("home", "away"), map(_team, teams))),
                "status": "scheduled" if statuses[0] == "-1" else "finished",
                "display_time_or_score": _one(header.nodes(cls="date")).text(),
                "missing": ["native_competition_and_season_missing",
                            "precise_kickoff_missing", "90minute_score_period_unproven"]}
    header = _one(root.nodes(cls="new-page-header"))
    name = _one(header.nodes(cls="name")).text()
    league = re.fullmatch(r"(英超|西甲|意甲|德甲|法甲)\s+(\d{2})/(\d{2})", name)
    title = _one(root.nodes(tag="title")).text()
    if not league or league[1] != NATIVE_COMPETITIONS.get(entity) or not re.fullmatch(
            re.escape(league[1]) + r"赛程-" + league[2] + "/" + league[3] + r"[—-]澳客", title):
        raise ValueError("okooo_native_competition_season_invalid")
    rows = []
    for group in root.nodes(cls="saiku-saicheng-listbox"):
        day = _one(group.nodes(cls="title", direct=True)).text()
        datetime.strptime(day, "%Y-%m-%d")
        for item in group.nodes(cls="item", direct=True):
            anchors = item.nodes(tag="a", cls="team", direct=True)
            if len(anchors) != 2:
                raise ValueError("okooo_native_match_teams_invalid")
            middle = _one(item.nodes(cls="middle", direct=True))
            match_kind, match_id, _ = endpoint("https://m.okooo.com" + middle.attrs["href"].strip())
            if match_kind != "match":
                raise ValueError("okooo_native_match_id_invalid")
            round_link = _one(item.nodes(cls="lunci", direct=True)).attrs["href"].strip()
            schedule_path = urlsplit(metadata["source_url"]).path.rstrip("/")
            round_match = re.fullmatch(re.escape(schedule_path) +
                                      r"/lunci-([1-9]\d*)-([1-9]\d*)-([1-9]\d*)/", round_link)
            if not round_match or round_match[3] not in ROUND_LAYOUT_IDS.get(entity, set()):
                raise ValueError("okooo_native_round_binding_invalid")
            teams = dict(zip(("home", "away"), map(_team, anchors)))
            if teams["home"]["team_id"] == teams["away"]["team_id"]:
                raise ValueError("okooo_native_duplicate_team")
            clocks = middle.nodes(cls="top", direct=True)
            if len(clocks) == 2:
                # 官网部分远期开赛行同时显示月日和时分；日期必须与分组一致。
                if clocks[0].text() != day[5:] or not re.fullmatch(r"\d{2}:\d{2}", clocks[1].text()):
                    raise ValueError("okooo_native_clock_date_conflict")
                clock = clocks[1].text()
            else:
                clock = _one(clocks).text()
            missing, kickoff, score = ["canonical_identity_unproven"], None, None
            if re.fullmatch(r"\d{2}:\d{2}", clock):
                kickoff = datetime.strptime(day + " " + clock, "%Y-%m-%d %H:%M").replace(
                    tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc).isoformat()
                status = "scheduled"
            else:
                status = {"完": "finished", "推迟": "postponed", "延期": "postponed",
                          "取消": "canceled", "中断": "interrupted"}.get(clock, "unknown")
                missing.append("precise_kickoff_missing")
                if status == "finished":
                    values = _one(middle.nodes(cls="score")).text()
                    parsed = re.fullmatch(r"(\d+)\s*:\s*(\d+)", values)
                    if not parsed:
                        raise ValueError("okooo_native_score_invalid")
                    score = {"home": int(parsed[1]), "away": int(parsed[2])}
                    missing.append("90minute_score_period_unproven")
                if status == "unknown":
                    missing.append("native_status_unqualified")
            year = day[:4]
            start = year if year[-2:] == league[2] else str(int(year) - 1)
            if start[-2:] != league[2] or (int(start) + 1) % 100 != int(league[3]):
                raise ValueError("okooo_native_season_date_conflict")
            rows.append({"id": match_id, "native_event_id": match_id, "fact_type": "fixture",
                "native_competition": league[1], "native_competition_id": entity,
                "native_season": round_match[2], "native_season_name": start + "-" + league[3],
                "round": int(round_match[1]), "teams": teams, "kickoff": kickoff,
                "native_date_beijing": day, "status": status, "score": score,
                "score_period": "provider_unspecified" if score is not None else None,
                "xg": None, "missing": missing})
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("okooo_native_empty_or_duplicate_events")
    return {"schema": "okooo_native_schedule_v1", "fixtures": rows}
