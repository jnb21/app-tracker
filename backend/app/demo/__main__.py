"""`uv run python -m app.demo`: reset the demo account's sample data now."""

import psycopg

from app.auth import service as auth_service
from app.config import DEMO_EMAIL, get_settings
from app.demo.service import reset_sample_data


def main() -> None:
    with psycopg.connect(str(get_settings().database_url)) as conn:  # commits on success
        reset_sample_data(conn, auth_service.save_demo_user(conn))
    print(f"Reset the sample data of {DEMO_EMAIL}.")


if __name__ == "__main__":
    main()
