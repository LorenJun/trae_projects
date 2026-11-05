"""Independent input reconstruction and temporal readback for full-chain OOF."""
import argparse
import copy
import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from domain.market_quality import assess_full_real_market
from domain.direction_market_cohort import reparse_asian
from scripts.research_change_market_residual import snapshot_index
from scripts.research_change_continuous_state import build_features as continuous
from scripts.research_change_adjusted_state import build_features as adjusted
from scripts.research_change_process import build_features as process
from scripts.research_change_opponent_style import build_features as style
from scripts.research_change_shots import build_features as shots
from scripts.research_change_uniform_history import build as uniform
import scripts.research_change_roster as roster
from scripts.research.research_complete_chain_oof import load, digest, leaves
from scripts.research_change_three_seasons import save


def verify(work):
    out = work/"complete_chain_oof_2026-11-01"
    raw = load(out/"raw.json")
    native = load(out/"native_features.json")
    spectral = load(out/"spectral_features.json")
    sampled = []
    for league in sorted({r["league"] for r in native}):
        for season in ("2025", "2026"):
            selected = sorted([r for r in native if r["league"] == league and r["season"] == season],
                              key=lambda r: (r["date"], r["id"]))
            sampled += [selected[len(selected)//2]]
    needed = {rid.split(":")[-1] for r in sampled for rid in leaves(r["roster_dependency_ids"])}
    docs, enriched = {}, None
    archive = work/"_research_archive/research_artifacts_2026-11-01.tar.zst"
    manifest = load(out/"restore_manifest.json")
    assert digest(archive) == manifest["archive_sha256"]
    proc = subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE)
    raw_doc_hashes = {}
    with tarfile.open(fileobj=proc.stdout, mode="r|") as t:
        for m in t:
            if m.name == "change_direction_shots_2026-10-31/enriched_raw.json":
                enriched = json.load(t.extractfile(m))
            elif m.name.startswith("change_direction_shots_2026-10-31/") and m.name.endswith(".raw"):
                if Path(m.name).stem in needed:
                    b = t.extractfile(m).read()
                    import hashlib
                    raw_doc_hashes[m.name] = hashlib.sha256(b).hexdigest()
                    docs[Path(m.name).stem] = json.loads(b)
    assert proc.wait() == 0 and enriched is not None and set(docs) == needed
    # Reconstruct individual pre-match rows from raw historical observations.
    old_raw = [r for r in raw if r["season"] in ("2025", "2026")]
    old_targets = [r for r in sampled if r["season"] == "2025"]
    old_built = process(old_raw, adjusted(old_raw, old_targets))
    current_built = continuous(old_raw, sampled)
    merged = {r["id"]: r for r in old_built+
              [q for q in current_built if q["season"] == "2026"]}
    rebuilt = style(old_raw, [merged[r["id"]] for r in sampled])
    rebuilt = shots(enriched, rebuilt)
    original_loader = roster.load_roster_doc
    # Reuse the actual parser on in-memory archived source bytes.
    class Source:
        def __init__(self, value):
            self.value = value
        def read_bytes(self):
            return json.dumps(self.value).encode()
    roster.load_roster_doc = lambda p: original_loader(Source(copy.deepcopy(docs[p.stem])))
    relevant = [r for r in enriched if r["id"].split(":")[-1] in needed]
    try:
        rebuilt = roster.build_features(relevant, rebuilt, Path("."))
    finally:
        roster.load_roster_doc = original_loader
    fields = ("change_features", "style_features", "shot_features", "roster_features")
    native_checks = 0
    fi = {r["id"]: r for r in sampled}
    for r in rebuilt:
        for field in fields:
            np.testing.assert_allclose(r[field], fi[r["id"]][field], atol=1e-10, rtol=0)
            native_checks += 1
    spectral_sample = []
    for league in sorted({r["league"] for r in spectral}):
        for season in ("2025", "2026"):
            rs = sorted([r for r in spectral if r["league"] == league and r["season"] == season],
                        key=lambda r: (r["date"], r["id"]))
            spectral_sample.append(rs[len(rs)//2])
    with contextlib.redirect_stdout(io.StringIO()):
        built_spectral = uniform(raw, spectral_sample)
    sfi = {r["id"]: r for r in spectral_sample}
    for r in built_spectral:
        for field in ("change_features", "style_features"):
            np.testing.assert_allclose(r[field], sfi[r["id"]][field], atol=1e-10, rtol=0)
    # Replacing target and all future outcomes must leave pre-match features unchanged.
    pollution = 0
    for target in spectral_sample:
        changed = copy.deepcopy(raw)
        for q in changed:
            if q["date"] >= target["date"]:
                q.update(goals=[70, 80], xg=[30., 40.], label=2,
                         process_statistics=[[99.]*8]*2)
        with contextlib.redirect_stdout(io.StringIO()):
            rb = uniform(changed, [target])[0]
        for field in ("change_features", "style_features"):
            np.testing.assert_array_equal(rb[field], sfi[target["id"]][field])
        pollution += 1
    priced = load(work/"change_direction_round39_2026-10-31/features.json")
    archive_markets = snapshot_index(work/"early_season_training_2026-10-28/full_cli/inputs/audited_inputs.json.gz")
    market_audit = []
    for r in priced:
        e = r["market_evidence"]
        if "path" in e:
            p = Path(e["path"])
            assert digest(p) == e["sha256"]
            snapshot = load(p)
        else:
            snapshot = archive_markets[e["canonical_snapshot_sha256"]]
        snapshot, corrections = reparse_asian(snapshot)
        gate = assess_full_real_market(snapshot)
        assert gate["passed"], (r["id"], gate)
        assert str(snapshot["match_id"]) == str(e.get("match_id", snapshot["match_id"]))
        inv = np.array([1/snapshot["欧赔"]["final"][k] for k in ("home", "draw", "away")])
        np.testing.assert_allclose(inv/inv.sum(), r["arms"]["market"], atol=1e-10, rtol=0)
        market_audit.append({"id": r["id"], "match_id": str(snapshot["match_id"]),
                             "captured_at": snapshot.get("captured_at"), "real_three_markets": True,
                             "raw_asian_reparse_corrections": len(corrections)})
    save(out/"input_verification.json", {
        "status": "PASS_INPUT_RECONSTRUCTION",
        "native_sampled_rows": len(sampled), "native_feature_arrays_rebuilt": native_checks,
        "spectral_sampled_rows": len(spectral_sample), "future_outcome_pollution_checks": pollution,
        "historical_roster_source_hashes": raw_doc_hashes,
        "real_market_rows": len(market_audit), "market_audit": market_audit,
        "scope": "sampled_feature_reconstruction_all_market_and_dependency_checks",
        "production_activation": False,
    })
    print("PASS_INPUT_RECONSTRUCTION", native_checks, pollution, len(market_audit), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    verify(p.parse_args().work.resolve())
