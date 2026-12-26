"""Separate Paddle worker. Never load the LM or evaluation labels."""
import argparse
import os
from pathlib import Path
from ..stem_only import pipeline as pp, worker
root = Path(__file__).resolve().parents[1]/"artifacts"
out = root/"review_v1"
config = pp.read_json(root/"mpr_gui_6x6_margin010_v1/manifest.json")["config"]
folder = Path(os.environ["XDG_CACHE_HOME"])/config["ocr"]["model_dir"]
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    pp.require_versions(config["packages"]["ocr"])
    pp.prepare_ocr(pp.ocr_config(config,folder,{"en","zh"}),True)
    with pp.journal(out) as db:
        jobs = pp.pending(db, "ocr")
        if not pp.records(db, "ocr_input"):
            raise RuntimeError("Prepare the external images before running OCR")
        print("Pending OCR images:", len(jobs))
        if args.smoke and jobs:
            from ..gpu_ocr_inventory import CudaReader, weights
            key, job = next(iter(jobs.items()))
            lang = job["gui_language"]
            spec = pp.ocr_config(config, folder, {lang})
            weights(spec)
            if pp.file_sha(Path(job["image_path"])) != job["image_sha256"]:
                raise ValueError("OCR image mismatch")
            result = CudaReader(lang, spec).inventory(job["image_path"])
            if result["status"] != "success":
                raise RuntimeError(f"OCR smoke failed: {result['errors']}")
            pp.save(db, "ocr", {key: result})
            print("Saved OCR smoke:", lang, len(result["visible_strings"]), result["gpu_provenance"])
        elif not args.smoke:
            worker.ocr(db,config,folder)
