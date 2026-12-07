"""本地公共对象交付；路径和文件名固定，恢复时复核相同正文。"""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from storage.revisions import canonical, digest, RevisionConflict


def workspace_sender(base_dir):
    root = Path(base_dir) / ".okooo-scraper/runtime/public_deliveries"

    def send(channel, envelope, *, idempotency_key):
        if channel not in ("workspace", "candidate_workspace") or not re.fullmatch(r"[a-f0-9]{64}", idempotency_key):
            raise ValueError("local_delivery_identity_invalid")
        destination_root = root
        if channel == "candidate_workspace":
            from domain.league_trial_delivery import project
            if envelope.get("kind") != "aggregate" or len(envelope.get("entries", [])) != 1:
                raise ValueError("local_trial_aggregate_required")
            source = envelope["entries"][0]["result"]
            current = project(base_dir, source)
            if not current or current.get("candidate_delivery_status") != "complete":
                raise ValueError("local_trial_verification_failed")
            from domain.selection_decision import restore_candidate
            envelope = restore_candidate(base_dir, current, source)
            destination_root = Path(base_dir) / ".okooo-scraper/runtime/candidate_deliveries"
        elif envelope.get("prediction_blocked") or envelope.get("is_current") is not True:
            raise ValueError("local_delivery_requires_current_publication")
        destination_root.mkdir(parents=True, exist_ok=True)
        destination = destination_root / (idempotency_key + ".json")
        text = canonical(envelope)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination_root, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            try:
                os.link(temporary, destination)
            except FileExistsError:
                if digest(json.loads(destination.read_text(encoding="utf-8"))) != digest(envelope):
                    raise RevisionConflict("local_delivery_idempotency_conflict")
            directory = os.open(destination_root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)
        return {"confirmed": True, "receipt_id": channel + ":" + idempotency_key}

    return send
