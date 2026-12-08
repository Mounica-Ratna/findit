"""Seed Firestore with 10 lost and 10 found demo items that produce clear matches."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.notification_agent import NotificationAgent
from app.firestore_client import get_store, now_iso

DEMO_PAIRS = [
    ("Bag", "Navy Herschel backpack with brown straps", "Navy Blue", "Herschel", "Herschel woven tag", "Main Library", "2026-12-07T14:15", "Yellow sticky note CS-204 and silver carabiner inside front pocket"),
    ("Electronics", "White wireless earbuds in charging case", "White", "SoundCore", "A3949", "Science Hall", "2026-12-07T11:00", "Small blue dot sticker inside lid"),
    ("Keys", "Dorm keys on blue campus lanyard", "Blue", "Campus Key", "Room 312", "Student Union", "2026-12-06T16:30", "Brass mailbox key and mini flashlight attached"),
    ("Water Bottle", "Cobalt insulated stainless water bottle", "Cobalt Blue", "Hydro Flask", "32 oz", "Recreation Center", "2026-12-06T09:45", "Mountain decal near base and dent on bottom"),
    ("Wallet / ID", "Brown leather bifold wallet", "Brown", "Fossil", "Fossil 1954", "North Dining Commons", "2026-12-05T13:20", "Library punch card and two transit tickets inside"),
    ("Electronics", "Silver 14-inch laptop sleeve with charger", "Silver", "Incase", "Incase", "Engineering Hall", "2026-12-05T17:10", "USB-C adapter with green tape wrapped on cable"),
    ("Clothing", "Charcoal zip-up fleece jacket size M", "Charcoal", "Patagonia", "Patagonia", "Arts & Humanities Building", "2026-12-04T15:00", "Name initials J.K. written on inner care tag"),
    ("Books / Notes", "Linear Algebra hardcover textbook", "Red", "Pearson", "5th Edition", "Main Library", "2026-12-04T10:30", "Blue highlighter notes on chapter 4"),
    ("Electronics", "Black scientific graphing calculator", "Black", "Texas Instruments", "TI-84 Plus", "Science Hall", "2026-12-03T14:00", "Initials R.M. scratched on back battery cover"),
    ("Bag", "Olive canvas tote bag with art supplies", "Olive", "Canvas Co", "Campus Art", "Arts & Humanities Building", "2026-12-03T12:15", "Set of 3 charcoal pencils in inner pouch"),
]


def seed(owner_uid: str = "demo-student-uid") -> None:
    """Populate 10 lost items, 10 found items, private_details, matches, and notifications."""
    db = get_store()
    notifier = NotificationAgent()
    ts = now_iso()

    for idx, (cat, desc, color, brand, vtext, bldg, occurred, clues) in enumerate(DEMO_PAIRS, start=1):
        lost_id = f"demo_lost_{idx:02d}"
        found_id = f"demo_found_{idx:02d}"
        match_id = f"{lost_id}__{found_id}"

        db.set_doc(
            "items",
            lost_id,
            {
                "id": lost_id,
                "type": "lost",
                "owner_uid": owner_uid,
                "category": cat,
                "description": desc,
                "color": color,
                "brand": brand,
                "visible_text": vtext,
                "location_building": bldg,
                "location_detail": "Main floor",
                "occurred_at": occurred,
                "storage_location": "",
                "photo_url": "/static/img/placeholder-item.svg",
                "status": "suggested",
                "created_at": ts,
            },
        )
        db.set_doc(
            "private_details",
            lost_id,
            {"item_id": lost_id, "owner_uid": owner_uid, "item_type": "lost", "clues": clues, "created_at": ts},
        )

        db.set_doc(
            "items",
            found_id,
            {
                "id": found_id,
                "type": "found",
                "owner_uid": "demo-finder-uid",
                "category": cat,
                "description": desc,
                "color": color,
                "brand": brand,
                "visible_text": vtext,
                "location_building": bldg,
                "location_detail": "Front desk",
                "occurred_at": occurred,
                "storage_location": "security_desk",
                "photo_url": "/static/img/placeholder-item.svg",
                "status": "open",
                "created_at": ts,
            },
        )
        db.set_doc(
            "private_details",
            found_id,
            {"item_id": found_id, "owner_uid": "demo-finder-uid", "item_type": "found", "clues": clues, "created_at": ts},
        )

        db.set_doc(
            "matches",
            match_id,
            {
                "id": match_id,
                "lost_item_id": lost_id,
                "found_item_id": found_id,
                "lost_owner_uid": owner_uid,
                "found_owner_uid": "demo-finder-uid",
                "score": 92 - idx,
                "score_breakdown": {"description": 55, "time": 18, "location": 19 - idx},
                "explanation": f"Matches {cat.lower()} ({color}, {brand}) reported at {bldg}.",
                "status": "suggested",
                "created_at": ts,
            },
        )

    notifier.notify(
        db,
        user_uid=owner_uid,
        title="10 demo matches ready",
        body="Explore your seeded matches and test VerificationAgent.",
        link="/matches",
    )
    print("Seeded 10 lost items, 10 found items, and 10 matches.")


if __name__ == "__main__":
    uid = os.getenv("DEMO_USER_UID", "demo-student-uid")
    seed(uid)
