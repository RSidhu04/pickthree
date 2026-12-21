"""Load the challenge's 30 synthetic listings into the database.

Idempotent: listings that already exist are left alone, so redeploying never
duplicates data or touches Maya's shortlist.
"""
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Listing

SEED_FILE = Path(__file__).parent / "data" / "properties.json"


def seed_listings(session: Session, path: Path = SEED_FILE) -> int:
    records = json.loads(path.read_text())
    existing = set(session.scalars(select(Listing.id)))
    added = 0
    for record in records:
        if record["id"] in existing:
            continue
        session.add(Listing(**{k: record.get(k) for k in Listing.FIELDS}))
        added += 1
    session.commit()
    return added
