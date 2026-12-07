import argparse
import concurrent.futures
import itertools
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request


def relabeling_orbit(pattern_str):
    """Expands a comma-separated pattern into its full S_m relabeling orbit."""
    pat = [int(x) for x in pattern_str.split(",")]
    m = max(pat)
    orbit = set()
    for perm in itertools.permutations(range(1, m + 1)):
        orbit.add(",".join(str(perm[x - 1]) for x in pat))
    return sorted(orbit)


# ================= RECOMMENDED LOW-HANGING-FRUIT BATCH =================
# Format: (human-readable label, list of comma-separated patterns)
PATTERN_SETS = [
    # 1. Unexplored length-5 binary symmetric orbits (siblings of O(12112))
    ("O(11212)", relabeling_orbit("1,1,2,1,2")),
    ("O(11221)", relabeling_orbit("1,1,2,2,1")),
    ("O(12121)", relabeling_orbit("1,2,1,2,1")),

    # 2. Unexplored non-Stirling pair & higher-multiplicity non-Stirling patterns
    ("{112, 122}", ["1,1,2", "1,2,2"]),
    ("{1112}", ["1,1,1,2"]),
    ("{1122}", ["1,1,2,2"]),
    ("{1112, 132}", ["1,1,1,2", "1,3,2"]),
    ("{1112, 312}", ["1,1,1,2", "3,1,2"]),

    # 3. Unexplored length-5 three-letter symmetric orbits
    ("O(12321)", relabeling_orbit("1,2,3,2,1")),
    ("O(12131)", relabeling_orbit("1,2,1,3,1")),
    ("O(12123)", relabeling_orbit("1,2,1,2,3")),

    # 4. Open problems from Laudone (Question 5.12 & generalized noncrossing)
    ("O(122221)", relabeling_orbit("1,2,2,2,2,1")),
    ("O(121212)", relabeling_orbit("1,2,1,2,1,2")),

    # 5. Selected n=4 probes in S_4 (Shankar Question 9.6)
    ("{2134, 3124}", ["2,1,3,4", "3,1,2,4"]),
    ("{1324, 2413}", ["1,3,2,4", "2,4,1,3"]),
    ("{1234, 4321}", ["1,2,3,4", "4,3,2,1"]),
]
# =======================================================================

EXECUTABLE = ".\\canon_counter.exe" if os.name == "nt" else "./canon_counter"
CHECKPOINT_FILE = "results_checkpoint.json"
LOCAL_DB_FILE = "local_oeis_db.json"

checkpoint_lock = threading.Lock()
oeis_lock = threading.Lock()
db_lock = threading.Lock()
last_oeis_call = 0.0
oeis_cache = {}


def atomic_write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def load_json_or_default(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def register_local_sequence(seq, label, axis_desc):
    with db_lock:
        db = load_json_or_default(LOCAL_DB_FILE, {"next_id": 1, "entries": []})
        for entry in db["entries"]:
            if entry["sequence"] == seq:
                return entry["id"]

        new_id = f"LOCAL_{db['next_id']:04d}"
        db["next_id"] += 1
        db["entries"].append({
            "id": new_id,
            "sequence": seq,
            "first_seen_pattern_set": label,
            "axis": axis_desc,
        })
        atomic_write_json(LOCAL_DB_FILE, db)
        return new_id


def query_oeis(seq, label, axis_desc, min_terms=3):
    global last_oeis_call
    if len(seq) < min_terms:
        return {"status": "too_short", "ids": [], "note": f"Only {len(seq)} term(s)"}

    key = tuple(seq)
    with oeis_lock:
        if key in oeis_cache:
            return oeis_cache[key]

        elapsed = time.time() - last_oeis_call
        if elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        last_oeis_call = time.time()

        query_str = ",".join(str(x) for x in seq)
        url = f"https://oeis.org/search?q={urllib.parse.quote(query_str)}&fmt=json"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CanonPermResearch/2.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            return {"status": "error", "ids": [], "note": str(e)}

        if isinstance(data, dict):
            results = data.get("results") or []
            total_count = data.get("count", len(results))
        elif isinstance(data, list):
            results = data
            total_count = len(results)
        else:
            results = []
            total_count = 0

        if total_count == 1 and len(results) == 1:
            num = results[0]["number"]
            out = {
                "status": "unique_match",
                "ids": [f"A{num:06d}"],
                "name": results[0].get("name", ""),
            }
        elif total_count == 0:
            local_id = register_local_sequence(seq, label, axis_desc)
            out = {
                "status": "new_local_entry",
                "ids": [local_id],
                "note": f"Not in OEIS; saved to {LOCAL_DB_FILE}",
            }
        else:
            ids = [f"A{r['number']:06d}" for r in results]
            out = {
                "status": "multiple_matches",
                "total_matches": total_count,
                "ids": ids,
                "note": f"Showing {len(ids)} of {total_count} matches",
            }

        oeis_cache[key] = out
        return out


def run_single_count(n, k, patterns, timeout_ms):
    cmd = [EXECUTABLE, str(n), str(k), str(timeout_ms)] + patterns
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out = proc.stdout.strip()
    if proc.returncode != 0 or out == "TIMEOUT" or not out.isdigit():
        return None
    return int(out)


def compute_pattern_set(label, patterns, checkpoint, args):
    with checkpoint_lock:
        entry = checkpoint.setdefault(label, {
            "patterns": patterns,
            "grid": {},          # grid[str(n)][str(k)] = int or None
            "done_n": [],
            "stopped_early_at_n": None,
            "oeis_fixed_n": {},
            "oeis_fixed_k": {},
            "oeis_fixed_k_div_nfact": {},
        })

    for n in range(1, args.max_n + 1):
        with checkpoint_lock:
            if entry["stopped_early_at_n"] is not None and n >= entry["stopped_early_at_n"]:
                break
            if n in entry["done_n"]:
                continue

        row = {}
        completed_k = 0
        timed_out_at = None

        for k in range(1, args.max_k + 1):
            val = run_single_count(n, k, patterns, args.timeout * 1000)
            if val is None:
                timed_out_at = k
                break
            row[str(k)] = val
            completed_k += 1

        seq_preview = [row[str(k)] for k in range(1, completed_k + 1)]
        stop_further_n = (n >= 2 and completed_k < 2)

        with checkpoint_lock:
            entry["grid"][str(n)] = row
            if n not in entry["done_n"]:
                entry["done_n"].append(n)
            if stop_further_n:
                entry["stopped_early_at_n"] = n + 1
            atomic_write_json(CHECKPOINT_FILE, checkpoint)

        status_msg = f"timeout@k={timed_out_at}" if timed_out_at else "full"
        early_msg = " [early-stop n]" if stop_further_n else ""
        print(f"[{label}] n={n:2d} ({status_msg}{early_msg}): {seq_preview}", flush=True)

        if stop_further_n:
            break


def run_oeis_analysis(checkpoint, max_n, max_k):
    print("\nRunning OEIS cross-checks (fixed n, fixed k, and fixed k divided by n!)...\n", flush=True)
    for label, entry in checkpoint.items():
        grid = entry["grid"]

        # 1. Fixed n, varying k
        for n in range(1, max_n + 1):
            row = grid.get(str(n), {})
            seq = []
            for k in range(1, max_k + 1):
                if str(k) not in row:
                    break
                seq.append(row[str(k)])
            if seq:
                res = query_oeis(seq, label, f"fixed n={n}")
                entry["oeis_fixed_n"][str(n)] = {"sequence": seq, "oeis": res}
                if res["status"] in ("unique_match", "new_local_entry"):
                    print(f"  [HIT] {label} | fixed n={n} | {seq} -> {res['status']}: {res['ids']} {res.get('name', '')}")

        # 2. Fixed k, varying n (raw and divided by n!)
        for k in range(1, max_k + 1):
            seq = []
            for n in range(1, max_n + 1):
                row = grid.get(str(n), {})
                if str(k) not in row:
                    break
                seq.append(row[str(k)])
            if seq:
                res = query_oeis(seq, label, f"fixed k={k}")
                entry["oeis_fixed_k"][str(k)] = {"sequence": seq, "oeis": res}
                if res["status"] in ("unique_match", "new_local_entry"):
                    print(f"  [HIT] {label} | fixed k={k} | {seq} -> {res['status']}: {res['ids']} {res.get('name', '')}")

                if len(seq) >= 3 and any(v > 0 for v in seq) and all(
                    v % math.factorial(i + 1) == 0 for i, v in enumerate(seq)
                ):
                    reduced = [v // math.factorial(i + 1) for i, v in enumerate(seq)]
                    res_red = query_oeis(reduced, label, f"fixed k={k} (div by n!)")
                    entry["oeis_fixed_k_div_nfact"][str(k)] = {"sequence": reduced, "oeis": res_red}
                    if res_red["status"] in ("unique_match", "new_local_entry"):
                        print(f"  [HIT] {label} | fixed k={k} (÷n!) | {reduced} -> {res_red['status']}: {res_red['ids']} {res_red.get('name', '')}")

        with checkpoint_lock:
            atomic_write_json(CHECKPOINT_FILE, checkpoint)

    # 3. Report potential canon-Wilf equivalences within the batch
    grid_sigs = {}
    for label, entry in checkpoint.items():
        sig = json.dumps(entry["grid"], sort_keys=True)
        grid_sigs.setdefault(sig, []).append(label)

    print("\n--- Identical (n, k) Grids (Candidate Canon-Wilf Equivalences) ---")
    found_equiv = False
    for labels in grid_sigs.values():
        if len(labels) > 1:
            found_equiv = True
            print("  " + "  ==  ".join(labels))
    if not found_equiv:
        print("  None found in this batch.")


def main():
    parser = argparse.ArgumentParser(description="Parallel Canon Permutation + OEIS Sweeper")
    parser.add_argument("--max-n", type=int, default=10, help="Maximum n (default: 10)")
    parser.add_argument("--max-k", type=int, default=10, help="Maximum k (default: 10)")
    parser.add_argument("--timeout", type=int, default=60, help="Seconds per (n,k) pair (default: 60)")
    parser.add_argument("--workers", type=int, default=0, help="Parallel workers (default: auto)")
    parser.add_argument("--skip-oeis", action="store_true", help="Compute counts only (for offline HPC nodes)")
    parser.add_argument("--oeis-only", action="store_true", help="Skip C++ runs; query OEIS from checkpoint")
    args = parser.parse_args()

    checkpoint = load_json_or_default(CHECKPOINT_FILE, {})

    if not args.oeis_only:
        if not os.path.exists(EXECUTABLE):
            print(f"Error: {EXECUTABLE} not found. Compile canon_counter.cpp first.")
            sys.exit(1)

        cpu_count = os.cpu_count() or 4
        workers = args.workers if args.workers > 0 else min(len(PATTERN_SETS), cpu_count)
        print(
            f"Running {len(PATTERN_SETS)} pattern sets on {workers} worker(s) "
            f"(max_n={args.max_n}, max_k={args.max_k}, timeout={args.timeout}s)...\n",
            flush=True,
        )

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(compute_pattern_set, label, pats, checkpoint, args)
                for label, pats in PATTERN_SETS
            ]
            for fut in concurrent.futures.as_completed(futures):
                fut.result()

    if not args.skip_oeis:
        run_oeis_analysis(checkpoint, args.max_n, args.max_k)

    print(f"\nAll done! Check {CHECKPOINT_FILE} and {LOCAL_DB_FILE}.")


if __name__ == "__main__":
    main()