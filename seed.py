"""Realistic sample data for a Philippine university campus (demo and testing)."""
import os
from datetime import timedelta

from werkzeug.security import generate_password_hash

import image_processing
import services
from database import execute, get_db, now_ph, now_str, query_all, query_one
from flask import current_app
from models import items as items_model
from models import users as users_model
from sample_images import make_item_image

PASSWORD = "Reclaim@2026"


def when(days, hour=10, minute=0):
    d = (now_ph() - timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return d.strftime("%Y-%m-%d %H:%M")


def stamp(days, hour=10):
    return when(days, hour) + ":00"


def run_if_empty():
    if query_one("SELECT COUNT(*) c FROM users")["c"] == 0:
        run()


def run(reset=False):
    if reset:
        db = get_db()
        for t in ("status_history", "activity_logs", "notifications", "recovery_records", "verification_records",
                  "claim_requests", "item_matches", "found_items", "lost_items", "users"):
            db.execute(f"DELETE FROM {t}")
        db.commit()
    if query_one("SELECT COUNT(*) c FROM users")["c"]:
        return
    pw = generate_password_hash(PASSWORD)
    U = {}
    for key, name, email, role, utype, idn, dept, phone in [
        ("sys", "Roberto Dimaculangan", "sysadmin@csu-cc.example.ph", "sysadmin", "staff", "EMP-0001", "Information Technology Office", "0917 555 0101"),
        ("adm", "Liza Magbanua", "admin@csu-cc.example.ph", "admin", "staff", "EMP-0112", "Student Affairs Office", "0917 555 0102"),
        ("adm2", "Ricardo Paraiso", "ricardo.paraiso@csu-cc.example.ph", "admin", "staff", "EMP-0118", "Student Affairs Office", "0917 555 0103"),
        ("maria", "Maria Santos", "maria.santos@csu-cc.example.ph", "user", "student", "2023-01482", "College of Nursing", "0917 555 0111"),
        ("juan", "Juan Dela Cruz", "juan.delacruz@csu-cc.example.ph", "user", "student", "2022-03317", "College of Engineering", "0917 555 0112"),
        ("angel", "Angelica Reyes", "angelica.reyes@csu-cc.example.ph", "user", "student", "2024-00765", "College of Education", "0917 555 0113"),
        ("mark", "Mark Villanueva", "mark.villanueva@csu-cc.example.ph", "user", "student", "2021-02290", "College of Information Technology", "0917 555 0114"),
        ("prof", "Prof. Elena Ramos", "elena.ramos@csu-cc.example.ph", "user", "faculty", "FAC-0456", "College of Science", "0917 555 0115"),
        ("kyle", "Kyle Bautista", "kyle.bautista@csu-cc.example.ph", "user", "student", "2023-05108", "College of Business", "0917 555 0116"),
    ]:
        U[key] = users_model.create(name, email, pw, role, utype, idn, dept, phone)
    ADM = U["adm"]
    folder = os.path.join(current_app.config["UPLOAD_FOLDER"], "items")
    os.makedirs(folder, exist_ok=True)
    counter = [0]

    def add(kind, user, days, hour, name, category, color, brand, desc, location, img=None, approve=True,
            distinguishing="", extra="", private="", storage="Guardhouse, Main Gate", anon=0, hours_later=1):
        counter[0] += 1
        data = {"user_id": U[user], "item_name": name, "category": category, "color": color, "brand": brand,
                "description": desc, "location": location}
        if kind == "lost":
            data.update(lost_at=when(days, hour), distinguishing=distinguishing or "None noted",
                        additional_details=extra, contact_info=f"{user}@csu-cc.example.ph")
        else:
            data.update(found_at=when(days, hour), storage_location=storage, additional_observations=extra,
                        private_details=private, is_anonymous=anon, contact_info="Student Affairs Office")
        if img:
            rel = f"items/seed-{counter[0]:03d}.jpg"
            full = os.path.join(current_app.config["UPLOAD_FOLDER"], rel)
            make_item_image(full, category, img[0], seed=img[1])
            data["image_path"], data["image_features"] = rel, image_processing.extract_features(full)
        item_id, _ = items_model.create_item(kind, data)
        created = stamp(days, min(hour + hours_later, 23))
        t = items_model.table(kind)
        execute(f"UPDATE {t} SET created_at = ?, updated_at = ? WHERE id = ?", (created, created, item_id))
        execute("UPDATE status_history SET created_at = ? WHERE item_type = ? AND item_id = ?", (created, kind, item_id))
        services.process_matches(kind, item_id)
        if approve is True:
            services.review_report(kind, item_id, "approve", "", ADM)
        elif approve == "reject":
            services.review_report(kind, item_id, "reject", "The description is too vague to identify an item. Please add details and resubmit.", ADM)
        return item_id

    # ---- Scenario 1: fresh strong match, owner has not claimed yet --------------------
    add("lost", "maria", 3, 14, "Black Samsung phone", "Mobile Phones", "Black", "Samsung",
        "Samsung Galaxy A54 in a black silicone case, lock screen is a beach photo.", "Computer Laboratory",
        img=("black", "phone-maria"), distinguishing="Cracked top-left corner and a small cat sticker on the case",
        extra="Phone has a blue lanyard strap")
    add("found", "juan", 3, 18, "Cellphone found on a table", "Mobile Phones", "Dark Gray", "Samsung",
        "Samsung phone with a cracked screen corner and a sticker on the back of the case.", "Hometel",
        img=("dark gray", "phone-maria"), private="Beach lock screen, blue lanyard strap, cat sticker", storage="Student Affairs Office")
    # ---- Scenario 2: claim under verification ---------------------------------------------
    j_lost = add("lost", "juan", 6, 9, "Navy blue JanSport backpack", "Bags and Backpacks", "Navy Blue", "JanSport",
                 "Backpack with laptop sleeve, contains engineering notebooks and a scientific calculator.",
                 "Academic Building (South Wing)", img=("navy blue", "bag-juan"),
                 distinguishing="Keychain shaped like a robot, white name tag stitched inside")
    b_found = add("found", "angel", 5, 17, "Blue backpack", "Bags and Backpacks", "Blue", "JanSport",
                  "Blue JanSport backpack left on a bench outside the laboratory.", "Academic Building (North Wing)",
                  img=("blue", "bag-juan"), anon=1, private="Robot keychain, notebooks labelled Statics and Dynamics",
                  storage="Academic Building faculty room")
    # ---- Scenario 3: sensitive item (student ID) ------------------------------------------
    add("lost", "angel", 4, 12, "Student ID card", "Identification Cards", "White", "Caraga State University, Cabadbaran Campus",
        "University ID with a blue lanyard, College of Education.", "Guidance Office",
        img=("white", "id-angel"), distinguishing="Corner chipped, photo has glasses")
    add("found", "mark", 4, 15, "ID card found on canteen table", "Identification Cards", "White", "Caraga State University, Cabadbaran Campus",
        "School ID card with blue lanyard.", "Administration Office", img=("white", "id-angel"),
        private="Name: Angelica Reyes, ID 2024-00765", storage="Student Affairs Office")
    # ---- Scenario 4: approved, ready for collection -------------------------------------
    add("lost", "mark", 14, 8, "Brown leather wallet", "Wallets and Purses", "Brown", "Fossil",
        "Bi-fold brown leather wallet with school ID, ATM cards and about 500 pesos.", "Main Gate",
        img=("brown", "wallet-mark"), distinguishing="Worn edges, initials MV embossed inside")
    add("found", "maria", 13, 17, "Brown wallet", "Wallets and Purses", "Brown", "Fossil",
        "Brown leather wallet found near the near the gate guard post.", "Main Gate", img=("brown", "wallet-mark"),
        private="Initials MV inside, several cards, 500 pesos", storage="Student Affairs Office")
    # ---- Scenario 5: returned items (history for charts) ----------------------------------
    add("lost", "prof", 25, 11, "Silver keys with Toyota keychain", "Keys", "Silver", "Toyota",
        "Set of three keys with a Toyota car key fob and a faculty room key.", "Highschool Building",
        img=("silver", "keys-prof"), distinguishing="Red rubber cover on the room key")
    add("found", "kyle", 24, 9, "Bunch of keys", "Keys", "Silver", "Toyota",
        "Three keys on a Toyota fob.", "Techno Building", img=("silver", "keys-prof"), private="Red rubber cover", storage="Techno Building office")
    add("lost", "kyle", 52, 13, "White wireless earphones", "Electronic Devices", "White", "Apple",
        "Apple AirPods in a charging case with a pink silicone cover.", "Grandstand", img=("white", "ear-kyle"),
        distinguishing="Pink cover with a small scratch")
    add("found", "mark", 51, 16, "Earphones case", "Electronic Devices", "White", "Apple",
        "White charging case with earphones inside, pink cover.", "Oval", img=("white", "ear-kyle"), private="Scratch on the pink cover")
    add("lost", "maria", 85, 10, "Blue umbrella", "Other Personal Belongings", "Blue", "",
        "Foldable blue umbrella with a wooden handle.", "Swimming Pool", distinguishing="Wooden handle with a leather strap")
    add("found", "juan", 84, 15, "Folding umbrella", "Other Personal Belongings", "Blue", "",
        "Blue folding umbrella with wooden handle.", "ROTC Office", private="Leather strap on the handle")
    # ---- Noise and workflow demos ---------------------------------------------------------
    add("lost", "kyle", 2, 10, "Gray Nike hoodie", "Clothing", "Gray", "Nike", "Gray zip-up hoodie, size medium.", "Grandstand",
        img=("gray", "hoodie-kyle"), distinguishing="Small ink stain on the left sleeve")
    add("found", "angel", 2, 16, "Black jacket", "Clothing", "Black", "Adidas", "Black windbreaker jacket.", "Oval",
        img=("black", "jacket-x"), private="Hall pass tucked in right pocket", storage="Grandstand ticket booth")
    add("lost", "angel", 1, 15, "Scientific calculator", "School Supplies", "Black", "Casio",
        "Casio fx-991 scientific calculator with a name sticker.", "CITTE Building", img=("black", "calc-angel"), distinguishing="Name sticker on the cover")
    add("lost", "maria", 1, 9, "Green notebook", "Books and Notebooks", "Green", "", "Green spiral notebook with anatomy notes.",
        "Highschool Building", approve=False, distinguishing="Doodles of a heart on the cover")
    add("found", "juan", 0, 8, "Purple water tumbler", "Other Personal Belongings", "Purple", "Hydro Flask",
        "Purple insulated tumbler with stickers.", "Swimming Pool", img=("purple", "tumbler"), approve=False, storage="Swimming Pool guard post")
    add("lost", "kyle", 8, 9, "Lost thing", "Other Personal Belongings", "Black", "", "I lost something.", "Grandstand",
        approve="reject")
    # ---- Unclaimed found items (older than 30 days) --------------------------------------
    add("found", "mark", 41, 14, "Prescription eyeglasses", "Other Personal Belongings", "Black", "",
        "Black-framed prescription eyeglasses in a gray case.", "Administration Office", img=("black", "glasses"),
        private="Case has a pharmacy receipt", storage="Student Affairs Office")
    add("found", "angel", 36, 11, "Scientific calculator", "School Supplies", "Gray", "Texas Instruments",
        "Gray calculator with scratched cover.", "Automotive Building", img=("gray", "calc-ti"), storage="Automotive Building office")

    # ---- Claims ----------------------------------------------------------------------------
    def match_between(lost_name, found_text):
        row = query_one("""SELECT m.id FROM item_matches m JOIN lost_items l ON l.id=m.lost_id JOIN found_items f ON f.id=m.found_id
                           WHERE l.item_name = ? AND f.item_name LIKE ? ORDER BY m.score DESC""", (lost_name, f"%{found_text}%"))
        if not row:
            return None
        owner = query_one("SELECT l.user_id FROM item_matches m JOIN lost_items l ON l.id=m.lost_id WHERE m.id = ?", (row["id"],))["user_id"]
        rows = services.visible_matches(owner_id=owner, match_id=row["id"])
        return (rows[0], users_model.get_by_id(owner)) if rows else None

    def claim(lost_name, found_text, answers, days_ago):
        found = match_between(lost_name, found_text)
        if not found:
            return None
        m, owner = found
        qa = [(q, answers.get(k, "Described in person at the office.")) for k, q in services.claim_questions(m["found_category"])]
        cid, _ = services.create_claim(m, owner, qa, None)
        execute("UPDATE claim_requests SET created_at = ? WHERE id = ?", (stamp(days_ago, 9), cid))
        return cid

    admin = users_model.get_by_id(ADM)
    c_juan = claim("Navy blue JanSport backpack", "Blue backpack", {
        "design": "Navy JanSport with a gray bottom panel and a robot keychain on the main zipper.",
        "marks": "White name tag stitched inside the laptop sleeve: J. Dela Cruz.",
        "contents": "Two engineering notebooks, a Casio calculator and a blue ballpen.",
        "proof": "I have a photo of me wearing it at the engineering fair.",
        "private": "A broken zipper pull on the front pocket replaced with a paper clip."}, 1)
    if c_juan:
        services.decide_claim(query_one("SELECT * FROM claim_requests WHERE id=?", (c_juan,)), "start", "", admin)
    c_mark = claim("Brown leather wallet", "Brown wallet", {
        "design": "Brown Fossil bi-fold with stitched edges.", "marks": "Initials MV embossed inside.",
        "contents": "School ID, BDO and GCash cards, about 500 pesos.", "proof": "Receipt photo saved on my phone.",
        "private": "A folded jeepney fare receipt behind the ID window.",
        "name_on_item": "Mark Villanueva, ID 2021-02290", "other_contents": "BDO debit card, library card, 500 pesos"}, 6)
    if c_mark:
        cl = lambda: query_one("SELECT * FROM claim_requests WHERE id=?", (c_mark,))
        services.decide_claim(cl(), "start", "", admin)
        services.decide_claim(cl(), "approve", "Presented school ID at the office and described the contents correctly.", admin, extra_review=True)
        services.prepare_collection(cl(), "Student Affairs Office", when(0)[:10], "Liza Magbanua", "Bring school ID", admin)
    for lost_name, found_text, days_ago, who in [("Silver keys with Toyota keychain", "Bunch of keys", 22, "Prof. Elena Ramos"),
                                                ("White wireless earphones", "Earphones case", 49, "Kyle Bautista"),
                                                ("Blue umbrella", "Folding umbrella", 82, "Maria Santos")]:
        cid = claim(lost_name, found_text, {}, days_ago)
        if cid:
            cl = lambda cid=cid: query_one("SELECT * FROM claim_requests WHERE id=?", (cid,))
            services.decide_claim(cl(), "start", "", admin)
            services.decide_claim(cl(), "approve", "Answers matched the hidden details.", admin)
            services.prepare_collection(cl(), "Student Affairs Office", when(days_ago - 1)[:10], "Ricardo Paraiso", "", admin)
            services.complete_return(cl(), when(days_ago - 2)[:10], who, "Ricardo Paraiso", "", admin)
            execute("UPDATE recovery_records SET returned_at = ?, created_at = ? WHERE claim_id = ?",
                    (stamp(days_ago - 2, 14), stamp(days_ago - 1, 10), cid))
            execute("UPDATE claim_requests SET decided_at = ? WHERE id = ?", (stamp(days_ago - 1, 9), cid))
    execute("UPDATE notifications SET created_at = datetime(created_at, '-1 hour') WHERE 1=0")
    services.log_activity("seed_loaded", "Sample campus data created", U["sys"])
    return True
