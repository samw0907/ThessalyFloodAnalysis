# scripts/run_processing.py
# Download the Sentinel-1 passes needed by the configured pairs from CDSE and
# geocode each to gamma0 RTC with pyroSAR/SNAP. Downloads run in a background
# thread; each pass is geocoded as soon as all its frames have arrived.
# Requires SNAP and CDSE credentials (CDSE_USER / CDSE_PASSWORD in config/.env).
# Run from the project root: python scripts/run_processing.py [--download-only]
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config, get_cdse_credentials, get_passes  # noqa: E402
from src.pipeline.download import download_pass, write_inventory  # noqa: E402
from src.pipeline.process import process_pass  # noqa: E402

_DONE = object()


def downloader(passes, config, out_queue, inventory, errors):
    user, password = get_cdse_credentials()
    try:
        for p in passes:
            record = download_pass(p, config, user, password)
            inventory.append(record)
            write_inventory(inventory, config)
            out_queue.put(record)
    except Exception as exc:  # reported by the main thread, which sets the exit code
        errors.append(exc)
        raise
    finally:
        out_queue.put(_DONE)


def main():
    config = load_config()
    download_only = "--download-only" in sys.argv
    passes = get_passes(config)
    print(f"{len(passes)} passes: " + ", ".join(f"{p['date']} (trk {p['track']})" for p in passes))

    q, inventory, errors, failed = queue.Queue(), [], [], []
    thread = threading.Thread(target=downloader, args=(passes, config, q, inventory, errors), daemon=True)
    thread.start()

    while True:
        record = q.get()
        if record is _DONE:
            break
        if download_only:
            continue
        t0 = time.time()
        try:
            process_pass(record["paths"], record["date"], config)
            print(f"  {record['date']} processed in {(time.time() - t0) / 60:.1f} min", flush=True)
        except Exception as exc:  # keep going with the other passes; reported below
            failed.append(f"{record['date']}: {exc}")
            print(f"  FAILED {record['date']}: {exc}", flush=True)
    thread.join()
    print(f"\nDownloaded {len(inventory)} of {len(passes)} passes"
          + ("" if download_only else f"; processed {len(inventory) - len(failed)}, failed {len(failed)}"))
    for f in failed:
        print(f"FAILED processing {f}")
    if errors:
        print(f"FAILED: download stopped with {type(errors[0]).__name__}: {errors[0]}")
    if errors or failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
