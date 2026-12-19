"""Application configuration and shared constants for ReClaim."""
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"


class Config:
    APP_NAME = "ReClaim"
    CAMPUS_NAME = "Caraga State University, Cabadbaran Campus"
    DATABASE = str(INSTANCE_DIR / "reclaim.db")
    # Uploads live outside /static so every photo is served through an
    # access-controlled route (found-item photos of IDs and wallets stay private).
    UPLOAD_FOLDER = str(INSTANCE_DIR / "uploads")
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024          # 6 MB per request
    ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_MINUTES = 5

    SHOW_DEMO_CREDENTIALS = True                   # set False for production
    SUPPORT_EMAIL = "lostandfound@csu-cc.example.ph"
    SUPPORT_PHONE = "(085) 555-0142"
    SUPPORT_OFFICE = "Student Affairs Office, Administration Office building"
    SUPPORT_HOURS = "Monday to Friday, 8:00 AM to 5:00 PM"


# --- Domain constants -------------------------------------------------------
CATEGORIES = [
    "Mobile Phones", "Wallets and Purses", "Identification Cards",
    "Bags and Backpacks", "Electronic Devices", "Books and Notebooks",
    "Keys", "Clothing", "Jewelry", "School Supplies", "Other Personal Belongings",
]
SENSITIVE_CATEGORIES = {"Identification Cards", "Wallets and Purses"}

STATUSES = [
    "Report Submitted", "Under Review", "Possible Match Found", "Claim Submitted",
    "Verification in Progress", "Approved", "Ready for Collection",
    "Successfully Returned", "Rejected", "Closed",
]
TIMELINE_STAGES = STATUSES[:8]
OPEN_STATUSES = [s for s in STATUSES if s not in ("Successfully Returned", "Rejected", "Closed")]
CLAIM_LOCKED_STATUSES = ("Claim Submitted", "Verification in Progress", "Approved", "Ready for Collection")

COLOR_CHOICES = [
    "Black", "White", "Gray", "Dark Gray", "Silver", "Red", "Maroon", "Pink", "Orange",
    "Yellow", "Gold", "Green", "Olive", "Teal", "Blue", "Navy Blue", "Light Blue",
    "Purple", "Brown", "Light Brown", "Beige", "Cream", "Multicolor", "Transparent",
]
USER_TYPES = ["student", "faculty", "staff"]
DISPOSITIONS = ["Held at Lost and Found", "Transferred to Student Affairs", "Donated", "Disposed"]

# Campus map locations (used for proximity scoring and the interactive map).
CAMPUS_LOCATIONS = [
    # name, zone, centre x, centre y, width, height  (grid: 100 wide x 142 tall, from the campus parade map)
    ("Main Gate", "Entrance", 80.5, 138.0, 15.8, 4.7),
    ("Academic Building (North Wing)", "Academic", 43.0, 108.0, 7.3, 22.5),
    ("Academic Building (South Wing)", "Academic", 50.3, 124.5, 23.0, 8.3),
    ("CITTE Building", "Academic", 14.9, 108.9, 20.4, 7.5),
    ("Automotive Building", "Academic", 14.9, 119.1, 20.4, 7.7),
    ("Computer Laboratory", "Academic", 83.2, 81.2, 22.3, 13.2),
    ("Hometel", "Services", 83.4, 68.3, 16.9, 10.3),
    ("Highschool Building", "Academic", 29.9, 63.0, 28.6, 10.2),
    ("Techno Building", "Academic", 51.4, 59.2, 8.3, 17.8),
    ("General Services Office", "Administration", 10.5, 79.1, 11.2, 10.5),
    ("Guidance Office", "Administration", 22.4, 79.1, 11.1, 10.5),
    ("Powerhouse", "Services", 34.5, 79.1, 11.8, 10.5),
    ("Administration Office", "Administration", 47.9, 79.1, 13.6, 10.5),
    ("ROTC Office", "Administration", 29.2, 28.5, 8.3, 8.1),
    ("LCO Office", "Administration", 29.4, 37.4, 8.5, 8.3),
    ("USG Office", "Administration", 29.4, 46.5, 8.5, 8.3),
    ("Swimming Pool", "Sports", 13.8, 38.4, 18.6, 24.7),
    ("Oval", "Sports", 64.2, 28.2, 19.1, 39.4),
    ("Grandstand", "Sports", 88.8, 30.0, 12.9, 26.4),
]

DEFAULT_SETTINGS = {
    "w_text": 30, "w_image": 25, "w_color": 15,
    "w_category": 10, "w_location": 10, "w_date": 10,
    "th_very_high": 85, "th_high": 70, "th_possible": 50,
    "min_store_score": 35,        # matches below this are not saved
    "duplicate_threshold": 80,    # duplicate-report warning level
    "text_full_score": 0.55,      # raw TF-IDF cosine that counts as a 100% text match
    "unclaimed_days": 30,
}
