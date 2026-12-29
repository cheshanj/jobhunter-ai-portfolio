#!/usr/bin/env python3
"""Generate a short-lived Apple OAuth client_secret JWT.

Apple requires a signed JWT as the client_secret for Sign In with Apple.
This JWT is valid for up to 6 months. Re-run before it expires.

Prerequisites:
    pip install PyJWT cryptography

Usage:
    python scripts/generate_apple_secret.py \\
        --key-file /path/to/AuthKey_XXXXXXXX.p8 \\
        --key-id XXXXXXXXXX \\
        --team-id XXXXXXXXXX \\
        --client-id com.yourname.jobhunter.web

Output:
    Prints the JWT to stdout. Store it as APPLE_CLIENT_SECRET in the private host's
    secret environment or ignored .env file.
"""
import argparse
import time

try:
    import jwt
except ImportError:
    raise SystemExit("Install PyJWT and cryptography first: pip install PyJWT cryptography")

parser = argparse.ArgumentParser(description="Generate Apple OAuth client_secret JWT")
parser.add_argument("--key-file", required=True, help="Path to AuthKey_XXXXXXXX.p8")
parser.add_argument("--key-id", required=True, help="Key ID from Apple Developer portal")
parser.add_argument("--team-id", required=True, help="Team ID from Apple Developer portal")
parser.add_argument("--client-id", required=True, help="Services ID (e.g. com.yourname.jobhunter.web)")
parser.add_argument("--expires-seconds", type=int, default=15_777_000, help="Validity in seconds (default ~6 months)")
args = parser.parse_args()

with open(args.key_file) as f:
    key = f.read()

now = int(time.time())
payload = {
    "iss": args.team_id,
    "iat": now,
    "exp": now + args.expires_seconds,
    "aud": "https://appleid.apple.com",
    "sub": args.client_id,
}

token = jwt.encode(payload, key, algorithm="ES256", headers={"kid": args.key_id})
print(token)
