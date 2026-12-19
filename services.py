"""Business logic: status changes, match processing, claims and recovery."""
import json

from flask import g, has_request_context, request

from config import SENSITIVE_CATEGORIES
from database import execute, get_db, get_locations, get_settings, now_str, query_all, query_one
from matching_engine import MatchingEngine, category_similarity
from models import items as items_model
from models.notifications import notify, notify_admins

CLOSED = ("Successfully Returned", "Rejected", "Closed")

CLAIM_QUESTIONS = [
    ("design", "What is the exact design of the item? (colors, patterns, case, logos, material)"),
    ("marks", "Are there unique scratches, marks or stickers? Where exactly are they?"),
    ("contents", "What is stored inside or attached to the item?"),
    ("proof", "Can you provide proof of ownership? (receipt, serial number, purchase date, saved photos)"),
    ("private", "Describe one feature of the item that was not included in the public report."),
]
SENSITIVE_QUESTIONS = [
    ("name_on_item", "What full name and ID or card number (or last four digits) appear on the item?"),
    ("other_contents", "List any other cards, cash amounts or papers kept inside."),
]


# ----- logging ----------------------------------------------------------------
def log_activity(action, details="", user_id=None):
    uid = user_id
    if uid is None and has_request_context() and g.get("user") is not None:
        uid = g.user["id"]
    ip = request.remote_addr if has_request_context() else None
    execute("INSERT INTO activity_logs (user_id, action, details, ip_address, created_at) VALUES (?,?,?,?,?)",
            (uid, action, (details or "")[:500], ip, now_str()))


# ----- statuses ---------------------------------------------------------------
def set_status(kind, item_id, status, note=None, actor_id=None):
    t = items_model.table(kind)
    row = query_one(f"SELECT status FROM {t} WHERE id = ?", (item_id,))
    if row is None or row["status"] == status:
        return
    execute(f"UPDATE {t} SET status = ?, updated_at = ? WHERE id = ?", (status, now_str(), item_id))
    execute("INSERT INTO status_history (item_type, item_id, status, note, actor_id, created_at) VALUES (?,?,?,?,?,?)",
            (kind, item_id, status, note, actor_id, now_str()))


def timeline(kind, item):
    """Stages for the visual recovery timeline."""
    from config import TIMELINE_STAGES
    reached = {}
    for h in items_model.history(kind, item["id"]):
        reached.setdefault(h["status"], h["created_at"])
    stages = []
    for name in TIMELINE_STAGES:
        state = "current" if name == item["status"] else ("done" if name in reached else "todo")
        stages.append({"name": name, "state": state, "at": reached.get(name)})
    return stages


# ----- matching ---------------------------------------------------------------
def get_engine():
    return MatchingEngine(get_settings(), get_locations())


def _corpus():
    docs = []
    for r in items_model.candidate_pool("lost"):
        docs.append(MatchingEngine.lost_document(r))
    for r in items_model.candidate_pool("found"):
        docs.append(MatchingEngine.found_document(r))
    return docs


def process_matches(kind, item_id):
    """Compare one report against all open opposite-type reports and save the results."""
    item = items_model.get_item(kind, item_id)
    if item is None or item["review_state"] == "rejected" or item["status"] in CLOSED:
        return 0
    item = dict(item)
    opposite = "found" if kind == "lost" else "lost"
    cands = [c for c in items_model.candidate_pool(opposite)
             if category_similarity(item["category"], c["category"]) > 0]
    engine = get_engine()
    min_store = get_settings()["min_store_score"]
    saved = 0
    for r in engine.rank(kind, item, cands, _corpus()):
        if r.score < min_store:
            continue
        lost_id, found_id = (item_id, r.item_id) if kind == "lost" else (r.item_id, item_id)
        now = now_str()
        execute(
            """INSERT INTO item_matches (lost_id, found_id, score, tier, breakdown, reasons, conflicts,
                                         created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(lost_id, found_id) DO UPDATE SET score=excluded.score, tier=excluded.tier,
                 breakdown=excluded.breakdown, reasons=excluded.reasons, conflicts=excluded.conflicts,
                 updated_at=excluded.updated_at""",
            (lost_id, found_id, r.score, r.tier, json.dumps(r.breakdown), json.dumps(r.reasons),
             json.dumps(r.conflicts), now, now))
        saved += 1
    publish_visible_matches()
    return saved


VISIBLE_SQL = """
    m.admin_status != 'dismissed' AND m.score >= :min
    AND l.review_state = 'approved' AND f.review_state = 'approved'
    AND l.status NOT IN ('Rejected','Closed','Successfully Returned')
    AND f.status NOT IN ('Rejected','Closed','Successfully Returned')
"""


def visible_matches(owner_id=None, lost_id=None, match_id=None):
    """Matches an owner may see: both reports approved, score at or above 'Possible Match'."""
    sql = f"""SELECT m.*, l.report_id AS lost_report_id, l.item_name AS lost_name, l.image_path AS lost_image,
                     l.user_id AS owner_id, l.status AS lost_status, l.category AS lost_category,
                     f.report_id AS found_report_id, f.item_name AS found_name, f.image_path AS found_image,
                     f.category AS found_category, f.status AS found_status
              FROM item_matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id
              WHERE {VISIBLE_SQL}"""
    args = {"min": get_settings()["th_possible"]}
    if owner_id is not None:
        sql += " AND l.user_id = :owner"
        args["owner"] = owner_id
    if lost_id is not None:
        sql += " AND m.lost_id = :lost"
        args["lost"] = lost_id
    if match_id is not None:
        sql += " AND m.id = :mid"
        args["mid"] = match_id
    return query_all(sql + " ORDER BY m.score DESC", args)


def publish_visible_matches():
    """Notify people about matches that have just become visible, and update statuses."""
    s = get_settings()
    rows = query_all(
        f"""SELECT m.id, m.score, m.tier, m.lost_id, m.found_id, l.user_id AS owner_id, l.item_name,
                   l.report_id AS lrid, f.report_id AS frid, f.user_id AS finder_id
            FROM item_matches m JOIN lost_items l ON l.id = m.lost_id JOIN found_items f ON f.id = m.found_id
            WHERE m.notified = 0 AND {VISIBLE_SQL}""", {"min": s["th_possible"]})
    for m in rows:
        notify(m["owner_id"], "Possible match found",
               f"Your lost report {m['lrid']} ({m['item_name']}) may match a found item "
               f"({m['tier']}, {m['score']:.0f}%). Review it and submit a claim if it is yours.",
               f"/matches/{m['id']}", "match")
        if m["finder_id"] != m["owner_id"]:
            notify(m["finder_id"], "Possible owner identified",
                   f"Your found report {m['frid']} may belong to someone who reported a loss. "
                   "Please keep the item safe while we verify.", f"/found/{m['found_id']}", "match")
        if m["score"] >= s["th_high"]:
            notify_admins("High-similarity match", f"{m['lrid']} and {m['frid']} scored {m['score']:.0f}%.",
                          f"/admin/matches?focus={m['id']}", "match")
        execute("UPDATE item_matches SET notified = 1 WHERE id = ?", (m["id"],))
        for kind, iid in (("lost", m["lost_id"]), ("found", m["found_id"])):
            t = items_model.table(kind)
            cur = query_one(f"SELECT status FROM {t} WHERE id = ?", (iid,))["status"]
            if cur in ("Report Submitted", "Under Review"):
                set_status(kind, iid, "Possible Match Found", "A possible match was detected")


def rematch_all():
    count = 0
    for kind in ("lost", "found"):
        for r in items_model.candidate_pool(kind):
            count += process_matches(kind, r["id"])
    return count


def find_duplicates(kind, data, user_id):
    """Existing open reports that look like a duplicate of *data* (before it is saved)."""
    pool = items_model.candidate_pool(kind)
    if kind == "lost":
        pool = [p for p in pool if p["user_id"] == user_id]
    threshold = get_settings()["duplicate_threshold"]
    scored = get_engine().duplicate_scores(kind, data, pool, _corpus())
    return [(e, s) for e, s in scored if s >= threshold][:3]


# ----- report review ----------------------------------------------------------
def review_report(kind, item_id, decision, note, admin_id):
    item = items_model.get_or_404(kind, item_id)
    label = "lost" if kind == "lost" else "found"
    if decision == "approve":
        items_model.update_fields(kind, item_id, review_state="approved", review_note=note or None,
                                  reviewed_by=admin_id, reviewed_at=now_str())
        if item["status"] == "Report Submitted":
            set_status(kind, item_id, "Under Review", note or "Approved by administrator", admin_id)
        notify(item["user_id"], "Report reviewed",
               f"Your {label} report {item['report_id']} was approved and is now being matched.",
               f"/{kind}/{item_id}", "review")
        process_matches(kind, item_id)
    else:
        items_model.update_fields(kind, item_id, review_state="rejected", review_note=note,
                                  reviewed_by=admin_id, reviewed_at=now_str())
        set_status(kind, item_id, "Rejected", note, admin_id)
        notify(item["user_id"], "Report rejected",
               f"Your {label} report {item['report_id']} was not accepted. Reason: {note}",
               f"/{kind}/{item_id}", "review")
    log_activity(f"report_{decision}", f"{item['report_id']}: {note or ''}", admin_id)


def reset_item_status(kind, item_id):
    """After a rejected claim: go back to 'Possible Match Found' or 'Under Review'."""
    item = items_model.get_item(kind, item_id)
    if item is None or item["status"] in CLOSED:
        return
    col = "found_id" if kind == "found" else "lost_id"
    has = query_one(
        f"SELECT 1 FROM item_matches m JOIN lost_items l ON l.id=m.lost_id JOIN found_items f ON f.id=m.found_id "
        f"WHERE m.{col} = :id AND {VISIBLE_SQL} LIMIT 1", {"id": item_id, "min": get_settings()["th_possible"]})
    set_status(kind, item_id, "Possible Match Found" if has else "Under Review", "Returned to matching")


def close_item(kind, item_id, user):
    from config import CLAIM_LOCKED_STATUSES
    item = items_model.get_or_404(kind, item_id)
    if item["user_id"] != user["id"] and user["role"] not in ("admin", "sysadmin"):
        return False, "You can only close your own reports."
    if item["status"] in CLAIM_LOCKED_STATUSES:
        return False, "This report has an active claim. Wait for the claim to finish first."
    if item["status"] == "Closed":
        return False, "This report is already closed."
    set_status(kind, item_id, "Closed", "Closed by " + ("owner" if item["user_id"] == user["id"] else "administrator"),
               user["id"])
    log_activity("report_closed", item["report_id"], user["id"])
    return True, "Report closed."


# ----- claims -----------------------------------------------------------------
def claim_questions(category):
    return CLAIM_QUESTIONS + (SENSITIVE_QUESTIONS if category in SENSITIVE_CATEGORIES else [])


def active_claim_for(lost_id=None, found_id=None):
    col, val = ("lost_id", lost_id) if lost_id else ("found_id", found_id)
    return query_one(f"SELECT * FROM claim_requests WHERE {col} = ? AND status NOT IN ('Rejected')", (val,))


def create_claim(match, user, answers, proof_path):
    sensitive = 1 if (match["found_category"] in SENSITIVE_CATEGORIES) else 0
    now = now_str()
    claim_id = execute(
        """INSERT INTO claim_requests (claim_code, match_id, lost_id, found_id, claimant_id, status,
                                       proof_path, sensitive, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (f"TMP-{now}-{match['id']}", match["id"], match["lost_id"], match["found_id"], user["id"],
         "Claim Submitted", proof_path, sensitive, now))
    code = f"CLM-{now[:4]}-{claim_id:05d}"
    execute("UPDATE claim_requests SET claim_code = ? WHERE id = ?", (code, claim_id))
    for question, answer in answers:
        execute("INSERT INTO verification_records (claim_id, question, answer, created_at) VALUES (?,?,?,?)",
                (claim_id, question, answer, now))
    set_status("lost", match["lost_id"], "Claim Submitted", f"Claim {code} submitted", user["id"])
    set_status("found", match["found_id"], "Claim Submitted", f"Claim {code} received", user["id"])
    notify(user["id"], "Claim submitted", f"Your claim {code} is waiting for administrator review.",
           f"/claims/{claim_id}", "claim")
    notify_admins("New claim to verify", f"{code} for {match['lost_report_id']} / {match['found_report_id']}"
                  + (" (sensitive item: additional review required)" if sensitive else ""),
                  f"/admin/claims/{claim_id}", "claim")
    log_activity("claim_submitted", code, user["id"])
    return claim_id, code


def decide_claim(claim, action, note, admin, extra_review=False):
    """Admin decisions: start | approve | reject. Returns (ok, message)."""
    cid = claim["id"]
    if claim["status"] not in ("Claim Submitted", "Verification in Progress"):
        return False, "This claim has already been decided."
    now = now_str()
    if action == "start":
        execute("UPDATE claim_requests SET status='Verification in Progress', admin_id=? WHERE id=?",
                (admin["id"], cid))
        set_status("lost", claim["lost_id"], "Verification in Progress", None, admin["id"])
        set_status("found", claim["found_id"], "Verification in Progress", None, admin["id"])
        notify(claim["claimant_id"], "Verification in progress",
               f"An administrator is reviewing your answers for claim {claim['claim_code']}.",
               f"/claims/{cid}", "claim")
        log_activity("claim_verification_started", claim["claim_code"], admin["id"])
        return True, "Verification started."
    if action == "approve":
        if claim["sensitive"] and not (extra_review and note):
            return False, ("Sensitive items need additional review: confirm it and write a verification note "
                           "describing what you checked.")
        execute("UPDATE claim_requests SET status='Approved', admin_id=?, admin_note=?, decided_at=?, "
                "additional_review_done=? WHERE id=?", (admin["id"], note or None, now, 1 if extra_review else 0, cid))
        execute("UPDATE item_matches SET admin_status='confirmed', updated_at=? WHERE id=?", (now, claim["match_id"]))
        set_status("lost", claim["lost_id"], "Approved", note, admin["id"])
        set_status("found", claim["found_id"], "Approved", note, admin["id"])
        notify(claim["claimant_id"], "Claim approved",
               f"Claim {claim['claim_code']} was approved. We will tell you when the item is ready for collection.",
               f"/claims/{cid}", "claim")
        log_activity("claim_approved", claim["claim_code"], admin["id"])
        return True, "Claim approved."
    if action == "reject":
        if not note:
            return False, "Please write a reason so the claimant understands the decision."
        execute("UPDATE claim_requests SET status='Rejected', admin_id=?, admin_note=?, decided_at=? WHERE id=?",
                (admin["id"], note, now, cid))
        execute("UPDATE item_matches SET admin_status='dismissed', updated_at=? WHERE id=?", (now, claim["match_id"]))
        reset_item_status("lost", claim["lost_id"])
        reset_item_status("found", claim["found_id"])
        notify(claim["claimant_id"], "Claim rejected",
               f"Claim {claim['claim_code']} could not be verified. Reason: {note}", f"/claims/{cid}", "claim")
        log_activity("claim_rejected", claim["claim_code"], admin["id"])
        return True, "Claim rejected."
    return False, "Unknown action."


def prepare_collection(claim, collection_location, collection_date, releasing, notes, admin):
    if claim["status"] != "Approved":
        return False, "Only approved claims can be prepared for collection."
    now = now_str()
    execute("""INSERT INTO recovery_records (claim_id, lost_id, found_id, collection_location, collection_date,
                   releasing_personnel, notes, final_status, created_by, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(claim_id) DO UPDATE SET collection_location=excluded.collection_location,
                   collection_date=excluded.collection_date, releasing_personnel=excluded.releasing_personnel,
                   notes=excluded.notes""",
            (claim["id"], claim["lost_id"], claim["found_id"], collection_location, collection_date,
             releasing, notes, "Ready for Collection", admin["id"], now))
    execute("UPDATE claim_requests SET status='Ready for Collection' WHERE id=?", (claim["id"],))
    set_status("lost", claim["lost_id"], "Ready for Collection", None, admin["id"])
    set_status("found", claim["found_id"], "Ready for Collection", None, admin["id"])
    notify(claim["claimant_id"], "Ready for collection",
           f"Your item is ready. Collect it at {collection_location} on {collection_date}. "
           "Bring a valid school ID.", f"/claims/{claim['id']}", "claim")
    log_activity("ready_for_collection", claim["claim_code"], admin["id"])
    return True, "Marked ready for collection."


def complete_return(claim, collection_date, receiving, releasing, notes, admin):
    if claim["status"] != "Ready for Collection":
        return False, "Prepare the item for collection first."
    if not (receiving and releasing and collection_date):
        return False, "Collection date, receiving person and releasing personnel are required."
    now = now_str()
    execute("""UPDATE recovery_records SET collection_date=?, receiving_person=?, releasing_personnel=?, notes=?,
               final_status='Successfully Returned', returned_at=? WHERE claim_id=?""",
            (collection_date, receiving, releasing, notes, now, claim["id"]))
    execute("UPDATE claim_requests SET status='Successfully Returned' WHERE id=?", (claim["id"],))
    set_status("lost", claim["lost_id"], "Successfully Returned", f"Received by {receiving}", admin["id"])
    set_status("found", claim["found_id"], "Successfully Returned", f"Released to {receiving}", admin["id"])
    found = items_model.get_item("found", claim["found_id"])
    notify(claim["claimant_id"], "Item returned", f"Claim {claim['claim_code']} is complete. Glad you got it back!",
           f"/claims/{claim['id']}", "claim")
    if found and found["user_id"] != claim["claimant_id"]:
        notify(found["user_id"], "Thank you for helping",
               f"The item from your found report {found['report_id']} was returned to its owner.",
               f"/found/{found['id']}", "info")
    log_activity("item_returned", claim["claim_code"], admin["id"])
    return True, "Item marked as successfully returned."
