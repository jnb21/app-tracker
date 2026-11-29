# Migrations

Numbered SQL files, applied in order by `app/migrate.py` (decision 3):

- Name them `NNN_lowercase_words.sql`, e.g. `001_create_users.sql`, numbered after the newest one.
- Each file runs in one transaction: all of it applies, or none of it.
- **Never edit a file that has already run.** The runner stores a checksum of each applied file and refuses to start if one changed. Fix mistakes with a new migration.
