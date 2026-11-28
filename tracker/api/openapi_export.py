"""Print the API's OpenAPI document. The dashboard generates its types from it.

    python -m tracker.api.openapi_export > dashboard/openapi.json
"""

import json

from tracker.api.main import create_app

if __name__ == "__main__":
    print(json.dumps(create_app(session_factory=lambda: None).openapi(), indent=2))
