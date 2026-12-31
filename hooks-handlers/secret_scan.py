"""Find secret values in text: what the guard and the secret hook check before anything leaves the machine.

Only formats that are recognisable for certain: provider key prefixes, private key blocks, a Supabase
service-role key (a JWT whose payload says so; the public anon key passes) and database URLs with a real
password for a host that isn't local. A plain random token can't be told from a hash, so it isn't
reported: the reviewer and the CI secret scan cover those. Twelve-factor III.
"""
import base64
import io
import json
import re
import sys

PATTERNS = (
    ("a private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])")),
    ("an Anthropic API key", re.compile(r"\bsk-ant-[0-9A-Za-z_\-]{20,}")),
    ("an OpenAI API key", re.compile(r"\bsk-(?!ant-)(?:proj-|svcacct-|admin-)?[0-9A-Za-z_\-]{20,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{36,}|github_pat_[0-9A-Za-z_]{60,})")),
    ("an AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a Stripe secret key", re.compile(r"\b[rs]k_live_[0-9A-Za-z]{20,}")),
    ("a Stripe test-mode secret key", re.compile(r"\b[rs]k_test_[0-9A-Za-z]{20,}")),  # reads and writes test data
    ("a Vercel token", re.compile(r"\bvcp_[0-9A-Za-z_\-]{20,}")),
    ("a Cloudflare API token", re.compile(r"\bcfut_[0-9A-Za-z_\-]{20,}")),
    # Resend's keys mix case and digits after re_; a snake_case name in code (re_render_the_whole_list) doesn't.
    ("a Resend API key", re.compile(r"\bre_(?=[0-9A-Za-z_]*[0-9])(?=[0-9A-Za-z_]*[A-Z])[0-9A-Za-z_]{20,}\b")),
    ("a Slack token", re.compile(r"\bxox[abeprs]-[0-9A-Za-z\-]{10,}")),
    ("a Slack webhook URL", re.compile(r"https://hooks\.slack\.com/services/T[0-9A-Z]+/B[0-9A-Z]+/[0-9A-Za-z]+")),
    ("a SendGrid API key", re.compile(r"\bSG\.[0-9A-Za-z_\-]{22}\.[0-9A-Za-z_\-]{43}")),
    ("a Supabase secret key", re.compile(r"\bsb_secret_[0-9A-Za-z_\-]{20,}")),
    ("a Supabase access token", re.compile(r"\bsbp_[0-9a-f]{40}\b")),
    ("an npm token", re.compile(r"\bnpm_[0-9A-Za-z]{36}\b")),
    ("an npm token", re.compile(r"_authToken\s*=\s*[\"']?(?!\$)[^\s\"'$]{16,}")),  # .npmrc, unless it's ${NPM_TOKEN}
    ("a Google OAuth client secret", re.compile(r"\bGOCSPX-[0-9A-Za-z_\-]{24,}")),
    ("a webhook signing secret", re.compile(r"\bwhsec_[0-9A-Za-z+/=]{24,}")),
    ("a PyPI token", re.compile(r"\bpypi-AgEIcHlwaS5vcmc[0-9A-Za-z_\-]{50,}")),
    ("a Hugging Face token", re.compile(r"\bhf_[0-9A-Za-z]{30,}\b")),
    ("a GitLab token", re.compile(r"\bglpat-[0-9A-Za-z_\-]{20,}")),
    ("an ElevenLabs API key", re.compile(r"\bsk_[0-9a-f]{48}\b")),
    ("a Cartesia API key", re.compile(r"\bsk_car_[0-9A-Za-z_\-]{20,}")),
    ("a Twilio API key SID", re.compile(r"\bSK[0-9a-f]{32}\b")),
    ("a Plane API key", re.compile(r"\bplane_api_[0-9a-f]{32}\b")),
    ("a Notion token", re.compile(r"\b(?:ntn_[0-9A-Za-z]{40,}|secret_[0-9A-Za-z]{43})\b")),
)
# A quick pass first: text without any of these can't hold a secret this module recognises.
MAYBE = re.compile(
    r"AIza|sk-|gh[pousr]_|github_pat_|AKIA|ASIA|_live_|_test_|vcp_|cfut_|re_|xox[abeprs]-|hooks\.slack\.com|SG\.|"
    r"sb_secret_|sbp_|npm_|plane_api_|ntn_|secret_[0-9A-Za-z]{43}|"
    r"_authToken|GOCSPX-|whsec_|pypi-|hf_|glpat-|sk_|\bSK[0-9a-f]{32}|PRIVATE KEY|eyJ|://"
)
JWT_RE = re.compile(r"\beyJ[0-9A-Za-z_\-]{8,}\.(eyJ[0-9A-Za-z_\-]{8,})\.[0-9A-Za-z_\-]{8,}")
DB_URL_RE = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|amqps?)://([^\s:/@'\"`]+):([^\s@/'\"`]+)@([^\s/:'\"`?]+)"
)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]", "host.docker.internal", "db", "postgres", "redis"}
PLACEHOLDER_PASSWORDS = {"password", "pass", "postgres", "secret", "changeme", "example", "root", "admin", "user"}
# A match containing one of these is a documented example or a placeholder, not a key.
PLACEHOLDER_WORDS = ("example", "dummy", "fake", "placeholder", "xxxx", "your", "redacted", "<", "${")
# Generated files whose hashes could look like keys by chance.
GENERATED = re.compile(
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|uv\.lock|poetry\.lock|"
    r"pdm\.lock|Cargo\.lock|go\.sum)$"
)


def find(text):
    """[(kind, masked match)] for each secret value in text, at most one per kind."""
    found, seen = [], set()
    if not MAYBE.search(text or ""):
        return found

    def add(kind, value, shown=None):
        if kind not in seen and (shown or not any(w in value.lower() for w in PLACEHOLDER_WORDS)):
            seen.add(kind)
            found.append((kind, shown or value[:6] + "…"))

    for kind, pattern in PATTERNS:
        for m in pattern.finditer(text):
            add(kind, m.group(0))
    for m in JWT_RE.finditer(text):
        claims = jwt_claims(m.group(1))
        if claims.get("role") == "service_role" and claims.get("iss") != "supabase-demo":  # local dev's key is public
            add("a Supabase service-role key", m.group(0))
    for m in DB_URL_RE.finditer(text):
        password, host = m.group(2), m.group(3).lower()
        if not placeholder_password(password) and not placeholder_host(host):
            add("a database URL with a password", m.group(0), shown=m.group(0).split("@", 1)[0].rsplit(":", 1)[0] + ":…")
    return found


def placeholder_password(password):
    low = password.lower()
    return (low in PLACEHOLDER_PASSWORDS or any(w in low for w in PLACEHOLDER_WORDS)
            or bool(re.search(r"[\[\]{}<>$*]", password)) or set(password) <= {"x", "X", "*", "."})


def placeholder_host(host):
    return (host in LOCAL_HOSTS or any(w in host for w in PLACEHOLDER_WORDS)
            or host.endswith((".test", ".invalid", ".localhost", ".local")))


def jwt_claims(payload):
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def describe(found):
    return " and ".join(f"{kind} ({masked})" for kind, masked in found)


STDIN = "-"  # the name that stands for standard input among main's paths
USAGE = "usage: secret_scan.py [file ...] (- or no file reads standard input)"


def scan(name, lines):
    """Print each line among lines (an iterable, read as it goes) that holds a secret value, by kind and line
    number, never the value. (whether one was found, how many lines were read)."""
    found, count = False, 0
    for number, line in enumerate(lines, 1):
        count = number
        for kind, _ in find(line):
            print(f"{name}:{number}: {kind}")
            found = True
    return found, count


def main(paths, stdin=None):
    """python3 secret_scan.py [file]...: each line of each file that holds a secret value, by kind and line number,
    never the value (/relay:verify runs it on an app's log output: twelve-factor XI). With no file, or -, it reads
    standard input (app 2>&1 | python3 secret_scan.py); with no file and standard input a terminal, it prints how to
    run it instead. Files are read line by line, so a large log isn't held whole. Exit 1 when one is found, 2 when a
    file can't be read or there's nothing to read (standard input closed, or empty when it's the only input: "No
    secret values found." would read as a log checked), else 0."""
    stdin = sys.stdin if stdin is None else stdin
    if stdin is None and (not paths or STDIN in paths):  # python3 secret_scan.py <&-: no standard input at all
        print("Standard input is closed: nothing was scanned.")
        return 2
    if not paths:
        try:
            terminal = stdin.isatty()
        except (AttributeError, ValueError, OSError):
            terminal = False
        if terminal:
            print(USAGE)
            return 2
    found = failed = empty = stdin_read = False
    for path in paths or [STDIN]:
        if path == STDIN:
            if stdin_read:
                continue  # standard input is read once
            stdin_read = True
            stream = getattr(stdin, "buffer", None)
            hit, count = scan("<stdin>", io.TextIOWrapper(stream, encoding="utf-8", errors="replace") if stream
                              else stdin)
            found, empty = found or hit, not count
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                hit, _ = scan(path, f)
        except OSError as e:
            print(f"{path}: can't be read ({e.strerror or e})")
            failed = True
            continue
        found = found or hit
    if empty and all(p == STDIN for p in paths or [STDIN]):  # standard input was the only input, and empty
        print("Standard input was empty: nothing was scanned.")
        return 2
    if not (found or failed):
        print("No secret values found.")
    return 2 if failed else 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
