#!/usr/bin/env python3
"""Deterministic Demo Mode dataset seeder & integrity verifier CLI.

Usage:
    python scripts/seed_demo.py          # Idempotent seed (DEMO_MODE=true required)
    python scripts/seed_demo.py --reset  # Cleanly reset demo data and re-seed
    python scripts/seed_demo.py --check  # Verify seeded personas, INR, and audit chain
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))
os.chdir(API_ROOT)

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.demo.dataset.seeder import (  # noqa: E402
    seed_demo_dataset,
    verify_demo_dataset,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="SellerResolve demo dataset manager")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Remove existing demo records and reseed deterministically.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify seeded demo counts, INR consistency, and HMAC audit chains.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON output.",
    )
    args = parser.parse_args()

    env = (getattr(settings, "ENV", "development") or "development").strip().lower()
    if env in {"production", "prod", "staging"}:
        print(
            json.dumps({"error": "Demo seeding is disabled in production/staging environments."}),
            file=sys.stderr,
        )
        return 1

    if not args.check and not bool(getattr(settings, "DEMO_MODE", False)):
        print(
            json.dumps({"error": "DEMO_MODE=true is required to run demo seeding."}),
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as db:
        if args.check:
            report = verify_demo_dataset(db)
            print(json.dumps(report, indent=2))
            return 0 if report.get("ok") else 1

        summary = seed_demo_dataset(db, reset=args.reset)
        report = verify_demo_dataset(db)
        output = {
            "summary": summary.to_dict(),
            "verification": report,
        }
        if args.json:
            print(json.dumps(output, indent=2))
        else:
            s = summary
            print(
                f"Demo seed complete (reset={s.reset_performed}): "
                f"sellers=+{s.sellers_created}, buyers=+{s.buyers_created}, "
                f"orders=+{s.orders_created}, cases=+{s.cases_created}, "
                f"approvals=+{s.approvals_created}, actions=+{s.actions_created}, "
                f"notifications=+{s.notifications_created}, skipped={s.skipped_existing}"
            )
            print(f"Verification ok={report['ok']} counts={report['counts']}")
        return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

