"""公开实体原文仅补证名称；不授予赛事、赛果或特征资格。"""
import json
import re
from urllib.parse import urlsplit

COUNTRIES = {"ligue_1": "Q142", "premier_league": "Q145", "la_liga": "Q29",
             "serie_a": "Q38", "bundesliga": "Q183"}


def _mapping(value):
    if not isinstance(value, dict):
        raise ValueError("native_name_registry_object_invalid")
    return value


def decode_registry(raw, metadata):
    url = urlsplit(metadata["source_url"])
    expected = metadata["source_entity"].removeprefix("name:")
    if (metadata["provider"] != "wikidata" or url.scheme != "https"
            or url.username or url.password or url.hostname != "www.wikidata.org"
            or not re.fullmatch(r"Q[1-9]\d*", expected)
            or url.path != "/wiki/Special:EntityData/" + expected + ".json"
            or url.query or url.fragment):
        raise ValueError("native_name_registry_endpoint_invalid")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("native_name_registry_duplicate_key")
            result[key] = value
        return result

    def reject(value):
        raise ValueError("native_name_registry_nonfinite")

    document = _mapping(json.loads(raw, object_pairs_hook=unique, parse_constant=reject))
    entities = document.get("entities")
    if not isinstance(entities, dict) or set(entities) != {expected}:
        raise ValueError("native_name_registry_entity_invalid")
    entity = _mapping(entities[expected])
    if (entity.get("id") != expected or entity.get("type") != "item"
            or type(entity.get("lastrevid")) is not int or entity["lastrevid"] <= 0):
        raise ValueError("native_name_registry_entity_invalid")
    prefix = "/entities/" + expected
    names = {}
    for language in ("en", "fr"):
        label = _mapping(entity.get("labels") or {}).get(language)
        values = ([("labels/" + language, label)] if label is not None else [])
        aliases = _mapping(entity.get("aliases") or {}).get(language, [])
        if not isinstance(aliases, list):
            raise ValueError("native_name_registry_aliases_invalid")
        values += [("aliases/" + language + "/" + str(index), value)
                   for index, value in enumerate(aliases)]
        for field, value in values:
            if (not isinstance(value, dict) or value.get("language") != language
                    or not isinstance(value.get("value"), str) or not value["value"].strip()):
                raise ValueError("native_name_registry_label_invalid")
            names[prefix + "/" + field + "/value"] = value["value"]
    if not names:
        raise ValueError("native_name_registry_names_missing")
    claims = {}
    for prop in ("P31", "P641", "P17"):
        claims[prop] = []
        entries = _mapping(entity.get("claims") or {}).get(prop, [])
        if not isinstance(entries, list):
            raise ValueError("native_name_registry_claims_invalid")
        for index, claim in enumerate(entries):
            claim = _mapping(claim)
            snak = _mapping(claim.get("mainsnak") or {})
            data = _mapping(snak.get("datavalue") or {})
            value = data.get("value") or {}
            if (claim.get("rank") in ("normal", "preferred")
                    and snak.get("snaktype") == "value" and snak.get("property") == prop
                    and data.get("type") == "wikibase-entityid"
                    and isinstance(value, dict) and value.get("entity-type") == "item"
                    and re.fullmatch(r"Q[1-9]\d*", str(value.get("id", "")))):
                claims[prop].append({"value": value["id"], "json_pointer": prefix +
                    "/claims/" + prop + "/" + str(index) + "/mainsnak/datavalue/value/id"})
    if ("Q476028" not in {v["value"] for v in claims["P31"]}
            or "Q2736" not in {v["value"] for v in claims["P641"]}):
        raise ValueError("native_name_registry_football_club_unproven")
    return {"schema": "native_name_registry_v1", "entity_id": expected,
            "revision": entity["lastrevid"], "names": names, "claims": claims}


def bind_registry(repository, fixture, sources, references, before):
    # Imported lazily to keep parsing independent of identity qualification.
    from domain.native_qualification import _record, _name_key
    from domain.source_capture import load_source_response, decode_source_document
    from domain.evidence_records import evidence_eligible
    if references is None:
        return sources, []
    if (not isinstance(references, dict) or not references
            or not set(references) <= {"home", "away"}):
        raise ValueError("native_name_registry_references_invalid")
    bindings, documents, connections = [], {}, {}
    for side, reference in references.items():
        row = _record(repository, reference, "source_response", before)
        raw, metadata = load_source_response(repository, reference)
        _record(repository, metadata.get("body_object"), "input_object", row["recorded_at"])
        if (metadata.get("provider") != "wikidata" or metadata.get("origin") != "network"
                or metadata.get("verified") is not True or not evidence_eligible(metadata, as_of=before)):
            raise ValueError("native_name_registry_source_unavailable")
        document = decode_source_document(raw, metadata)
        if {v["value"] for v in document["claims"]["P17"]} != {COUNTRIES.get(fixture["league"])}:
            raise ValueError("native_name_registry_country_mismatch")
        documents[side] = document
        connections[side] = []
        for meta, native in sources:
            team = native["teams"][side]
            names = (native.get("native_team_names") or {}).get(side, {})
            anchor = names.get("english_name") if meta["provider"] == "okooo" else team["source_name"]
            matches = [pointer for pointer, name in document["names"].items()
                       if isinstance(anchor, str) and _name_key(name) == _name_key(anchor)]
            if not matches:
                raise ValueError("native_name_registry_team_anchor_mismatch")
            connections[side].append({"provider": meta["provider"], "team_id": team["team_id"],
                "anchor": anchor, "anchor_pointer": (
                    (native.get("native_name_pointers") or {}).get(side, {}).get("english_name")
                    if meta["provider"] == "okooo" else native["json_pointer"] +
                    ("/h/title" if side == "home" else "/a/title")
                    if meta["provider"] == "understat" else native["json_pointer"] +
                    "/" + side + "Team/name"),
                "registry_pointer": matches[0], "registry_source": reference})
        # A registry that also matches the opposing team cannot disambiguate.
        for meta, native in sources:
            other = "away" if side == "home" else "home"
            other_name = ((native.get("native_team_names") or {}).get(other, {}).get("english_name")
                          if meta["provider"] == "okooo" else native["teams"][other]["source_name"])
            if isinstance(other_name, str) and any(
                    _name_key(name) == _name_key(other_name) for name in document["names"].values()):
                raise ValueError("native_name_registry_duplicate_team")
        bindings += [reference, metadata["body_object"]]
    if len({doc["entity_id"] for doc in documents.values()}) != len(documents):
        raise ValueError("native_name_registry_duplicate_team")
    enriched = []
    for meta, native in sources:
        names = {side: dict(values) for side, values in (native.get("native_team_names") or {}).items()}
        pointers = {side: dict(values) for side, values in (native.get("native_name_pointers") or {}).items()}
        for side, document in documents.items():
            for index, (pointer, value) in enumerate(document["names"].items()):
                field = "registry_name_" + str(index)
                names.setdefault(side, {})[field] = value
                pointers.setdefault(side, {})[field] = references[side]["record_id"] + "#" + pointer
        enriched.append((meta, {**native, "native_team_names": names, "native_name_pointers": pointers,
            "native_registry_connections": connections}))
    return tuple(enriched), bindings
