"""Copy validated Gemma responses from the interrupted strict-parser run."""

from collections import Counter
from contextlib import closing
import fcntl
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from mpr_crosslocale.inference.runtime import software_versions

from . import archive as a, additional_prep as p, qgo_baseline as q
from ..stem_only.pipeline import journal, records, save

STRICT_PARSER_SHA = "587d8a0e2aa72bdd5667da153985954658edafb098bc4e81d0020a70a5edc9c5"


def recover(source, out):
    if source == out or not source.is_relative_to(a.ROOT.parent.resolve()):
        raise ValueError("Recovery requires a separate output and a source inside the workspace")
    destination = out / "gemma"
    if destination.exists():
        report = q.read_json(destination / "recovery.json")
        if report["source"] != str(source):
            raise ValueError("The existing journal was recovered from another source")
        return report

    with (source / ".run.lock").open("r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((source / name).exists() for name in ("ready.json", "qwen_text")):
            raise ValueError("The supported recovery source was interrupted during Gemma preprocessing")
        contract = q.read_json(source / "preprocess_contract.json")
        if (contract["mode"] != "gpu" or contract["software"] != software_versions()
                or contract["source_sha256"]["additional_prep.py"] != STRICT_PARSER_SHA):
            raise ValueError("The source does not belong to this GPU experiment and strict-parser version")
        db_path = source / "gemma/journal.sqlite"
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("The source SQLite journal failed its integrity check")
            jobs = records(db, "text_input")
            saved = records(db, "text")
        if not saved.keys() <= jobs.keys() or Counter(j["family"] for j in jobs.values()) != {
            "t_stem_auto": 5565, "stem_translate_gui": 6200, "full_translate_gui": 6200, "options": 948
        }:
            raise ValueError("Unexpected Gemma job sets in the recovery source")

        validated, original_valid, recovered, retry = {}, Counter(), Counter(), Counter()
        for key, old in saved.items():
            job = jobs[key]
            value = p.parse_text(old["raw"], job)
            if old["value"] is not None and value != old["value"]:
                raise ValueError(f"The revised validator changed an already valid response at {key}")
            family = job["family"]
            if value is None:
                retry[family] += 1
                continue
            validated[key] = {**old, "value": value}
            (recovered if old["value"] is None else original_valid)[family] += 1
        report = {"source": str(source), "source_journal_sha256": q.file_hash(db_path),
                  "source_contract_sha256": q.file_hash(source / "preprocess_contract.json"),
                  "jobs": len(jobs), "original_valid": dict(original_valid), "recovered_fences": dict(recovered),
                  "retry_invalid": dict(retry), "remaining": len(jobs) - len(validated)}
        with TemporaryDirectory(prefix=".gemma-recovery-", dir=out) as directory:
            scratch = Path(directory) / "gemma"
            scratch.mkdir()
            with journal(scratch) as db:
                save(db, "text_input", jobs)
                save(db, "text", validated)
            a.write_json(scratch / "recovery.json", report)
            scratch.rename(destination)
    print(f"Gemma recovery: {len(validated)} saved responses reusable, {report['remaining']} jobs pending", flush=True)
    return report
