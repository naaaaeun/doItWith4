"""Generate private codes locally. Output is not automatically installed or saved."""

import argparse
import json
import secrets

parser = argparse.ArgumentParser(
    description="Create trial and developer codes for Render Environment."
)
parser.add_argument("--testers", type=int, default=3)
args = parser.parse_args()
if not 0 <= args.testers <= 100:
    parser.error("--testers must be between 0 and 100")
print("TEST_ACCESS_CODES:")
print(
    json.dumps(
        {f"tester{i}": secrets.token_urlsafe(18) for i in range(1, args.testers + 1)}
    )
)
print("\nDEVELOPER_ACCESS_CODES:")
print(json.dumps({"developer1": secrets.token_urlsafe(24)}))
print("\nSESSION_SECRET (manual setup only):")
print(secrets.token_urlsafe(40))
print("\nPaste settings into Render. This command does not change an existing server.")
print(
    "Never publish this output. Developer codes bypass trial API quotas and incur real API charges."
)
