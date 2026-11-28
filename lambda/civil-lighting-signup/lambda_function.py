"""
Civil Lighting Design - Newsletter Signup Lambda
Proxies newsletter signups to Buttondown's authenticated REST API server-side,
bypassing the public Turnstile-gated embed-subscribe endpoint (which fails to
render for many visitors). The Buttondown API key lives only in this Lambda's
environment and is never exposed to the browser.
"""

import json
import os
import re
import urllib.request
import urllib.error

BUTTONDOWN_API_KEY = os.environ.get("BUTTONDOWN_API_KEY", "")
BUTTONDOWN_SUBSCRIBERS_URL = "https://api.buttondown.com/v1/subscribers"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

CORS_HEADERS = {
    "Content-Type": "application/json",
}


def respond(status_code, body):
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body),
    }


def handle_subscribe(body):
    email = body.get("email", "")
    email = email.strip() if isinstance(email, str) else ""

    if not email or not EMAIL_RE.match(email) or len(email) > 254:
        return respond(400, {"error": "Please enter a valid email address."})

    beta = None
    if body.get("beta") is not None:
        beta, error = clean_beta(body.get("beta"))
        if error:
            return respond(400, {"error": error})
        # Written before the Buttondown call so an application is never lost,
        # whatever the Buttondown plan accepts. Search the log group for this prefix.
        wants_newsletter = body["beta"].get("newsletter") is True
        print("BETA_APPLICATION " + json.dumps({"email": email, **beta, "newsletter": wants_newsletter}))
        if not wants_newsletter:
            # Declined the newsletter: not sent to Buttondown, so no
            # confirmation email and no subscription. The log line is the record.
            return respond(200, {"status": "beta_requested"})

    payload = {"email_address": email, "type": "unactivated"}
    if beta:
        payload["tags"] = [BETA_TAG]
        payload["metadata"] = {"beta_" + k: v for k, v in beta.items()}

    try:
        try:
            # "add" merges the tag and answers into an existing subscriber.
            post_subscriber(payload, collision="add" if beta else None)
        except urllib.error.HTTPError as e:
            # Tags and metadata are plan features on Buttondown. If the plan
            # refuses them, still subscribe the person; the log line has the rest.
            if not beta or e.code not in (402, 403):
                raise
            print(f"Buttondown refused beta tag/metadata ({e.code}); subscribing without them")
            post_subscriber({"email_address": email, "type": "unactivated"})
        return respond(200, {"status": "beta_requested" if beta else "subscribed"})
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8") if e.fp else ""
        print(f"Buttondown API error {e.code}: {error_body}")
        if e.code == 400 and re.search(r"already|exist", error_body, re.IGNORECASE):
            return respond(200, {"status": "beta_requested" if beta else "already_subscribed"})
        if beta:
            # The application is in the log; do not make the person retry.
            return respond(200, {"status": "beta_requested"})
        return respond(502, {"error": "We couldn't complete your subscription. Please try again."})
    except Exception as e:
        print(f"Buttondown request error: {e}")
        if beta:
            return respond(200, {"status": "beta_requested"})
        return respond(502, {"error": "We couldn't complete your subscription. Please try again."})


BETA_TAG = "beta"
BETA_LIMITS = {"name": 120, "organization": 160, "role": 120, "work": 2000}
BETA_SWITCH = ("yes", "maybe", "no")


def clean_beta(raw):
    """Validate the evarilux.com beta form. Returns (fields, error)."""
    if not isinstance(raw, dict):
        return None, "Invalid beta request."
    fields = {}
    for key, limit in BETA_LIMITS.items():
        value = raw.get(key, "")
        value = " ".join(value.split()) if isinstance(value, str) else ""
        if not value:
            return None, "Please fill in every field."
        fields[key] = value[:limit]
    if raw.get("switch") not in BETA_SWITCH:
        return None, "Please answer the last question."
    fields["switch"] = raw["switch"]
    return fields, None


def post_subscriber(payload, collision=None):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Token {BUTTONDOWN_API_KEY}",
    }
    if collision:
        headers["X-Buttondown-Collision-Behavior"] = collision
    req = urllib.request.Request(
        BUTTONDOWN_SUBSCRIBERS_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        response.read()


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    if method == "OPTIONS":
        return respond(200, {})

    body_str = event.get("body", "{}")
    if event.get("isBase64Encoded"):
        import base64
        body_str = base64.b64decode(body_str).decode("utf-8")

    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        return respond(400, {"error": "Invalid JSON body."})

    return handle_subscribe(body)
