import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Iterator, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ranking, summary
from .assumptions import Assumptions
from .db import Base, make_engine, make_session_factory
from .models import Listing, Setting, ShortlistEntry
from .seed import seed_listings

log = logging.getLogger("pickthree")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
ASSUMPTIONS_KEY = "assumptions"

Strategy = Literal["flip", "rental"]


class NoteIn(BaseModel):
    note: str = Field("", max_length=2000)


def create_app(database_url: str | None = None) -> FastAPI:
    engine = make_engine(database_url)
    SessionLocal = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            added = seed_listings(s)
            if added:
                log.info("Seeded %d listings", added)
        yield
        engine.dispose()

    app = FastAPI(title="PickThree", lifespan=lifespan)
    app.state.engine = engine
    app.state.SessionLocal = SessionLocal

    def get_session(request: Request) -> Iterator[Session]:
        with request.app.state.SessionLocal() as s:
            yield s

    # --- helpers ---

    def load_assumptions(s: Session) -> Assumptions:
        row = s.get(Setting, ASSUMPTIONS_KEY)
        if row is None:
            return Assumptions()
        # Unknown or invalid saved keys fall back to defaults instead of crashing.
        try:
            return Assumptions(**row.value)
        except Exception:  # noqa: BLE001
            log.warning("Saved assumptions were invalid; using defaults")
            return Assumptions()

    def shortlist_map(s: Session) -> dict[str, ShortlistEntry]:
        return {e.listing_id: e for e in s.scalars(select(ShortlistEntry))}

    def evaluated(s: Session, strategy: str, stress: bool, include_pending: bool) -> tuple[list[dict], Assumptions]:
        a = load_assumptions(s)
        listings = [l.as_dict() for l in s.scalars(select(Listing))]
        rows = ranking.evaluate(listings, a, strategy, stress=stress, include_pending=include_pending)
        saved = shortlist_map(s)
        for r in rows:
            entry = saved.get(r["id"])
            r["shortlisted"] = entry is not None
            r["note"] = entry.note if entry else ""
        return rows, a

    # --- routes ---

    @app.get("/api/health")
    def health():
        return {"ok": True, "database": engine.dialect.name, "ai_summaries": summary.enabled()}

    @app.get("/api/assumptions")
    def get_assumptions(s: Session = Depends(get_session)):
        return {"assumptions": load_assumptions(s).model_dump(), "defaults": Assumptions().model_dump()}

    @app.put("/api/assumptions")
    def put_assumptions(body: Assumptions, s: Session = Depends(get_session)):
        row = s.get(Setting, ASSUMPTIONS_KEY)
        if row is None:
            s.add(Setting(key=ASSUMPTIONS_KEY, value=body.model_dump()))
        else:
            row.value = body.model_dump()
        s.commit()
        return {"assumptions": body.model_dump()}

    @app.post("/api/assumptions/reset")
    def reset_assumptions(s: Session = Depends(get_session)):
        row = s.get(Setting, ASSUMPTIONS_KEY)
        if row is not None:
            s.delete(row)
            s.commit()
        return {"assumptions": Assumptions().model_dump()}

    @app.get("/api/listings")
    def list_listings(strategy: Strategy = "flip", stress: bool = False, include_pending: bool = False,
                      s: Session = Depends(get_session)):
        rows, a = evaluated(s, strategy, stress, include_pending)
        pending_hidden = 0 if include_pending else s.query(Listing).filter(Listing.status == "Pending").count()
        return {"strategy": strategy, "stress": stress, "include_pending": include_pending,
                "pending_hidden": pending_hidden, "assumptions": a.model_dump(), "listings": rows}

    @app.get("/api/listings/{listing_id}")
    def get_listing(listing_id: str, strategy: Strategy = "flip", stress: bool = False,
                    include_pending: bool = False, s: Session = Depends(get_session)):
        rows, _ = evaluated(s, strategy, stress, include_pending)
        found = next((r for r in rows if r["id"] == listing_id), None)
        if found is None and not include_pending:
            rows, _ = evaluated(s, strategy, stress, True)
            found = next((r for r in rows if r["id"] == listing_id), None)
        if found is None:
            raise HTTPException(404, f"No listing with id {listing_id}")
        return found

    @app.get("/api/shortlist")
    def get_shortlist(strategy: Strategy = "flip", stress: bool = False, s: Session = Depends(get_session)):
        # Include pending here: a saved deal should not vanish from the shortlist.
        rows, _ = evaluated(s, strategy, stress, include_pending=True)
        saved = shortlist_map(s)
        picked = [r for r in rows if r["id"] in saved]
        picked.sort(key=lambda r: saved[r["id"]].added_at)
        return {"strategy": strategy, "stress": stress, "listings": picked}

    @app.put("/api/shortlist/{listing_id}")
    def save_to_shortlist(listing_id: str, body: NoteIn, s: Session = Depends(get_session)):
        if s.get(Listing, listing_id) is None:
            raise HTTPException(404, f"No listing with id {listing_id}")
        entry = s.get(ShortlistEntry, listing_id)
        if entry is None:
            entry = ShortlistEntry(listing_id=listing_id, note=body.note)
            s.add(entry)
        else:
            entry.note = body.note
        s.commit()
        return {"listing_id": listing_id, "note": entry.note, "shortlisted": True}

    @app.delete("/api/shortlist/{listing_id}")
    def remove_from_shortlist(listing_id: str, s: Session = Depends(get_session)):
        entry = s.get(ShortlistEntry, listing_id)
        if entry is not None:
            s.delete(entry)
            s.commit()
        return {"listing_id": listing_id, "shortlisted": False}

    @app.post("/api/listings/{listing_id}/summary")
    def summarize(listing_id: str, strategy: Strategy = "flip", s: Session = Depends(get_session)):
        if not summary.enabled():
            raise HTTPException(503, "AI summaries are off. Set ANTHROPIC_API_KEY on the server to turn them on.")
        listing = get_listing(listing_id, strategy=strategy, stress=False, include_pending=True, s=s)
        evaluation = listing["evaluations"].get(strategy)
        if evaluation is None:
            raise HTTPException(422, "This listing has missing data for that strategy, so there is nothing to summarize.")
        try:
            text = summary.generate(listing, strategy, evaluation)
        except httpx.HTTPError as exc:
            log.warning("AI summary failed: %s", exc)
            raise HTTPException(502, "The AI service did not respond. The numbers above are unaffected.") from exc
        money, pct = summary.allowed_values(listing, evaluation, load_assumptions(s).model_dump())
        mismatches = summary.verify_numbers(text, money, pct)
        return {"summary": text, "verified": not mismatches, "mismatches": mismatches}

    # --- frontend ---

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    # GET and HEAD: Render's startup probe and uptime checkers send HEAD /,
    # which returned 405 when this route only accepted GET.
    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    return app


logging.basicConfig(level=logging.INFO)
app = create_app()
