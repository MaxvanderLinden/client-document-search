"""Make an API key for one holder (docs/decisions.md, decision 7).

    uv run python scripts/new_api_key.py reviewer1

Prints the key, to send to its holder, and the entry to add to API_KEY_HASHES in the
server's .env. The server stores only the hash, so a lost key is replaced, not recovered.
"""

import argparse
import json
import secrets

from client_document_search.auth import hash_api_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Make an API key for one holder.")
    parser.add_argument("holder", help="who the key is for, such as a reviewer's first name")
    args = parser.parse_args()

    key = secrets.token_urlsafe(32)  # 256 random bits
    print(f"Key for {args.holder} (send it privately; it isn't stored):\n  {key}\n")
    print("Entry for API_KEY_HASHES in the server's .env:")
    print(f"  {json.dumps({args.holder: hash_api_key(key)})}")


if __name__ == "__main__":
    main()
