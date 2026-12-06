"""Export a local, opt-in PeerTail tender queue. Does not modify dashboard scoring."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from benchmark_peer_tail import QUEUE_SHARE, split_features, stable_tie_keys
from integration import build_integrated_data
from peer_tail import CHANNELS, PeerTail
from screen import ROOT
from tender_screen import TENDER_FEATURES, tender_features

QUEUE_COLUMNS = ("bid_reference", "score", "leading_channel", "outside_training_support")


def tender_queue(stable_ids: np.ndarray, ranks: dict[str, np.ndarray]) -> list[dict]:
    """Return the top fixed-budget holdout ranks, in stable hash order for ties."""
    if len(stable_ids) == 0:
        return []
    if len(set(stable_ids)) != len(stable_ids):
        raise ValueError("Held-out tender IDs are not unique.")
    if any(not str(item).isascii() or not str(item).isdecimal() for item in stable_ids):
        raise ValueError("Held-out tender IDs must be canonical decimal PhilGEPS references.")
    score = ranks["score"]
    tie = stable_tie_keys(stable_ids, 0, 0)
    top = np.lexsort((tie, -score))[:max(1, round(QUEUE_SHARE * len(score)))]
    channels = CHANNELS["tender"]
    records = []
    for idx in top:
        rarity = ranks["channels"][idx]
        channel = "tied" if rarity[0] == rarity[1] else channels[int(np.argmax(rarity))]
        records.append({
            "bid_reference": str(stable_ids[idx]),
            "score": float(score[idx]),
            "leading_channel": channel,
            "outside_training_support": bool(np.any(ranks["outside_training_support"][idx])),
        })
    return records


def write_queue(path: Path, rows: list[dict]) -> None:
    """Write to an explicit, new local CSV only; never replace an existing path."""
    if path.suffix.casefold() != ".csv":
        raise ValueError("Queue output must be a new .csv file.")
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--rank-output", type=Path, help="Write the top 5%% only to a new local .csv file.")
    action.add_argument("--explain-id", help="Explain exactly one held-out tender by its exact reference.")
    args = parser.parse_args()
    if args.rank_output and (args.rank_output.suffix.casefold() != ".csv" or args.rank_output.exists()):
        parser.error("--rank-output must be a new local .csv file; it will not be overwritten.")
    frame = tender_features(build_integrated_data(args.data_dir).tenders)
    groups, matrices = split_features(frame.sort_values(["published_day", "bid_reference"]), TENDER_FEATURES)
    model = PeerTail.fit("tender", matrices["Training"], matrices["Calibration"])
    holdout = matrices["Evaluation"]
    ids = groups["Evaluation"]["bid_reference"].astype(str).to_numpy()
    if args.explain_id:
        idx = np.flatnonzero(ids == args.explain_id)
        if len(idx) != 1:
            parser.error("--explain-id must uniquely identify a held-out tender in this data edition.")
        print(json.dumps(model.explain(holdout[idx[0]]), indent=2, allow_nan=False))
        return
    try:
        rows = tender_queue(ids, model.rank(holdout))
        write_queue(args.rank_output, rows)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Wrote {len(rows)} experimental tender ranks from {len(ids)} held-out records to the new local CSV.")


if __name__ == "__main__":
    main()
