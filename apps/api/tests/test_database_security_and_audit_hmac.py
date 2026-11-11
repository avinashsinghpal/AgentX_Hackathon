from __future__ import annotations

import os
from pathlib import Path
import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.audit import AuditChainState, AuditLog
from app.services.audit import AuditLogService, compute_audit_hash, format_canonical_iso


def test_production_fails_when_database_url_missing_or_contains_buntykishunty():
    """Startup must fail fast when DATABASE_URL is missing or contains buntykishunty in production."""
    # Test containing buntykishunty
    with pytest.raises(ValueError, match="buntykishunty"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            AUDIT_HMAC_KEY="b" * 32,
            DATABASE_URL="postgresql+psycopg://sellerresolve:buntykishunty@localhost:5432/db",
        )

    # Test missing in production
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            AUDIT_HMAC_KEY="b" * 32,
            DATABASE_URL=None,
        )


def test_production_fails_when_audit_hmac_key_missing():
    """Startup must fail fast when AUDIT_HMAC_KEY is unset or too short in production."""
    with pytest.raises(ValueError, match="AUDIT_HMAC_KEY"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            AUDIT_HMAC_KEY=None,
        )

    with pytest.raises(ValueError, match="AUDIT_HMAC_KEY"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            AUDIT_HMAC_KEY="short-key",
        )


def test_no_buntykishunty_in_repository():
    """Assert zero occurrences of target forbidden string across the entire codebase."""
    forbidden = ("bunty" + "kishunty").lower()
    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    found = []
    ignored = {".git", ".venv", "node_modules", ".next", ".pytest_cache", "__pycache__"}
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in ignored]
        for f in files:
            file_path = Path(root) / f
            if file_path.name == "test_database_security_and_audit_hmac.py":
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                if forbidden in content.lower():
                    found.append(str(file_path.relative_to(repo_root)))
            except Exception:
                pass
    assert found == [], f"Found forbidden credential in: {found}"


def test_audit_mixed_chain_verification_and_tampering(db: Session):
    """Test that verify_chain succeeds on mixed v1 and v2 rows, and catches unkeyed forgery."""
    from datetime import UTC, datetime
    from app.services.audit import GENESIS_HASH, chain_key_for

    seller_id = "test_mixed_chain_seller"
    chain_key = chain_key_for(seller_id)

    # Step 1: Manually insert a legacy v1 row (unkeyed SHA-256)
    ts1 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    ts1_iso = format_canonical_iso(ts1)
    payload1 = {"order_number": "ORD-LEGACY-1"}
    hash1 = compute_audit_hash(
        prev_hash=GENESIS_HASH,
        timestamp_iso=ts1_iso,
        seller_id=seller_id,
        case_id=None,
        actor_id=None,
        actor_role="seller",
        action="legacy.event",
        payload=payload1,
        hash_version=1,
    )
    rec1 = AuditLog(
        seller_id=seller_id,
        chain_key=chain_key,
        sequence=1,
        actor_role="seller",
        action="legacy.event",
        payload=payload1,
        prev_hash=GENESIS_HASH,
        current_hash=hash1,
        hash_version=1,
        timestamp=ts1,
    )
    db.add(rec1)
    state = AuditChainState(
        chain_key=chain_key,
        last_hash=hash1,
        last_sequence=1,
    )
    db.add(state)
    db.commit()

    # Step 2: Append a new v2 row via AuditLogService.log_action (uses HMAC-SHA256)
    rec2 = AuditLogService.log_action(
        db=db,
        action="order.created",
        actor_role="seller",
        seller_id=seller_id,
        payload={"order_number": "ORD-NEW-2"},
    )
    assert rec2.hash_version == 2
    assert rec2.prev_hash == hash1

    # Verify mixed v1 -> v2 chain passes
    valid, err = AuditLogService.verify_chain(db, seller_id=seller_id)
    assert valid is True, err

    # Step 3: Tamper with rec2 by recomputing its hash WITHOUT the secret HMAC key (unkeyed SHA-256 forgery)
    forged_hash = compute_audit_hash(
        prev_hash=rec2.prev_hash,
        timestamp_iso=format_canonical_iso(rec2.timestamp),
        seller_id=rec2.seller_id,
        case_id=rec2.case_id,
        actor_id=rec2.actor_id,
        actor_role=rec2.actor_role,
        action=rec2.action,
        payload=rec2.payload,
        hash_version=1,  # Attacker uses unkeyed SHA-256
    )
    rec2.current_hash = forged_hash
    state.last_hash = forged_hash
    db.commit()

    valid_after_tamper, err_after = AuditLogService.verify_chain(db, seller_id=seller_id)
    assert valid_after_tamper is False
    assert err_after is not None and "Tampered record" in err_after
