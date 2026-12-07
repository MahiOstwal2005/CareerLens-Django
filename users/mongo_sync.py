import re
from pymongo import MongoClient
from django.conf import settings
from django.contrib.auth.models import User
from users.models import UserProfile

_mongo_client = None

def get_mongo_db():
    global _mongo_client
    if _mongo_client is None:
        try:
            _mongo_client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=5000)
        except Exception as e:
            print("MongoDB Atlas connection error:", e)
            return None
    try:
        return _mongo_client[settings.MONGO_DB_NAME]
    except Exception as e:
        print("MongoDB Atlas database error:", e)
        return None


def check_user_exists_in_mongo(username=None, email=None):
    """
    Check if a username or email exists in MongoDB Atlas (case-insensitive).
    """
    db = get_mongo_db()
    if db is None:
        return False

    query = []
    if username:
        query.append({"username": {"$regex": f"^{re.escape(username.strip())}$", "$options": "i"}})
    if email:
        query.append({"email": {"$regex": f"^{re.escape(email.strip())}$", "$options": "i"}})

    if not query:
        return False

    try:
        match = db.users.find_one({"$or": query})
        return match is not None
    except Exception as e:
        print("Error checking user in MongoDB Atlas:", e)
        return False


def sync_user_to_mongodb(user):
    """
    Upsert user details from SQLite to MongoDB Atlas so both databases are identical.
    """
    db = get_mongo_db()
    if db is None or user is None:
        return False

    try:
        profile, _ = UserProfile.objects.get_or_create(user=user)
        user_doc = {
            "django_id": user.id,
            "username": user.username,
            "email": user.email or "",
            "role": "student/job-seeker",
            "college": profile.college,
            "program": profile.program,
            "semester": profile.semester,
            "skills": profile.skills,
            "areas_of_interest": profile.areas_of_interest,
            "portfolio_url": profile.portfolio_url,
            "resume_link": profile.resume_link,
            "github_url": profile.github_url,
            "linkedin_url": profile.linkedin_url,
        }

        # Match by username or django_id and upsert
        db.users.update_one(
            {"$or": [{"username": user.username}, {"django_id": user.id}]},
            {"$set": user_doc},
            upsert=True
        )
        return True
    except Exception as e:
        print(f"Failed to sync user {user.username} to MongoDB Atlas:", e)
        return False


def sync_all_users_to_mongo():
    """
    Synchronizes all existing SQLite users to MongoDB Atlas and cleans up orphans.
    """
    db = get_mongo_db()
    if db is None:
        return False

    try:
        # Sync all SQL users
        for user in User.objects.all():
            sync_user_to_mongodb(user)

        # Remove any mongo documents that don't exist in SQL
        sql_usernames = set(User.objects.values_list("username", flat=True))
        for m_user in list(db.users.find()):
            m_username = m_user.get("username")
            if m_username not in sql_usernames:
                db.users.delete_one({"_id": m_user["_id"]})

        return True
    except Exception as e:
        print("Failed to sync all users to MongoDB Atlas:", e)
        return False
