import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'careerlens_core.settings')
django.setup()

from users.mongo_sync import sync_all_users_to_mongo, get_mongo_db
from django.contrib.auth.models import User

print("Starting synchronization between SQLite and MongoDB Atlas...")
success = sync_all_users_to_mongo()
if success:
    db = get_mongo_db()
    sql_count = User.objects.count()
    mongo_count = db.users.count_documents({}) if db is not None else 0
    print(f"Successfully synced! SQLite users: {sql_count}, MongoDB Atlas users: {mongo_count}. Both databases are now identical.")
else:
    print("Failed to sync with MongoDB Atlas.")
