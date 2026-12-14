"""Print the API's OpenAPI description as JSON, for the frontend's generated types.

Run with `uv run python -m app.openapi` (the frontend's `npm run api:types` does). It only builds
the schema: no database connection is opened.
"""

import json

from app.main import app

if __name__ == "__main__":
    print(json.dumps(app.openapi(), indent=2))
