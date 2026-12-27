#!/usr/bin/env bash
set -euo pipefail

# Compare the static origin and the API with the same browser-style preflight.
# Only GET and OPTIONS on discovery artifacts. No inference or booking requests.
if [[ ${1:-} == --naviboat ]]; then
  [[ $# == 1 ]] || { printf 'Usage: %s --naviboat\n' "$0" >&2; exit 2; }
  set -- https://naviboat.onrender.com/naviboat https://naviboat-api.onrender.com/naviboat
elif (($# == 0)); then
  set -- \
    https://api.naviguide.fr/naviguide_partner \
    https://api.blueintelligence.online/blue_intelligence_partner
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
origin=${NAVIBOAT_PARTNER_ORIGIN:-https://naviboat.example}

header() {
  awk -v name="$1" '
    /^HTTP\// { value = ""; next }
    tolower($1) == name ":" {
      sub(/^[^:]*:[[:space:]]*/, "")
      sub(/\r$/, "")
      value = value == "" ? $0 : value "," $0
    }
    END { print value }
  ' "$work/headers"
}

probe() {
  local method=$1 url=$2 status allow methods headers
  local request_headers=(-H "Origin: $origin")
  if [[ $method == OPTIONS ]]; then
    request_headers+=(-H 'Access-Control-Request-Method: GET' -H 'Access-Control-Request-Headers: content-type')
  fi
  if ! status=$(curl -q -sS --proto '=https' --connect-timeout 5 --max-time 15 \
    --request "$method" "${request_headers[@]}" \
    --dump-header "$work/headers" --output "$work/body" --write-out '%{http_code}' "$url"); then
    printf '  %s %s HTTP %s (connection or TLS failure)\n' "$method" "$url" "$status"
    return 1
  fi
  allow=$(header access-control-allow-origin)
  printf '  %s %s HTTP %s, Access-Control-Allow-Origin %s\n' "$method" "$url" "$status" "${allow:-missing}"
  [[ $allow == '*' ]] || return 1
  if [[ -n $(header access-control-allow-credentials) ]]; then
    printf '  Unexpected credentials header on a public discovery resource\n'
    return 1
  fi
  if [[ $method == GET ]]; then
    [[ $status == 200 ]]
  else
    methods=$(header access-control-allow-methods)
    headers=$(header access-control-allow-headers | tr '[:upper:]' '[:lower:]')
    [[ $status == 200 || $status == 204 ]] &&
      [[ ,${methods//[[:space:]]/}, == *,GET,* ]] &&
      [[ $headers == '*' || ,${headers//[[:space:]]/}, == *,content-type,* ]]
  fi
}

verify() {
  local url=$1 info host base network manifest entry asset front failed=0
  printf '%s\n' "$url"
  if ! info=$(python3 - "$url" <<'PY'
import re
import sys
from urllib.parse import urlsplit

url = urlsplit(sys.argv[1])
if (url.scheme != "https" or not url.hostname or url.username is not None or
        url.query or url.fragment or not re.fullmatch(r"/[a-zA-Z0-9_-]+", url.path)):
    sys.exit("Expected a named HTTPS partner network URL.")
print(url.hostname, f"https://{url.netloc}", url.path[1:])
PY
  ); then
    return 1
  fi
  read -r host base network <<< "$info"
  if ! command -v timeout >/dev/null || ! command -v getent >/dev/null; then
    printf '  DNS %s checked by curl only\n' "$host"
  elif timeout 6 getent ahosts "$host" >/dev/null; then
    printf '  DNS %s resolved\n' "$host"
  else
    printf '  DNS %s unavailable on this host\n' "$host"
  fi

  manifest="$base/agent-manifest.json"
  probe OPTIONS "$manifest" || failed=1
  probe GET "$manifest" || return 1
  if ! entry=$(python3 - "$work/body" "$base" "$network" <<'PY'
import json
import sys
from urllib.parse import urljoin, urlsplit

try:
    with open(sys.argv[1], encoding="utf-8") as manifest:
        entries = json.load(manifest)["networks"]
    entry, = (item for item in entries if item["name"] == sys.argv[3])
    asset = urlsplit(urljoin(sys.argv[2] + "/", entry["hocon"]))
    if (asset.scheme != "https" or asset.netloc != urlsplit(sys.argv[2]).netloc
            or asset.query or asset.fragment or not entry["front_man"]):
        raise ValueError
    print(asset.geturl(), entry["front_man"])
except (ValueError, KeyError, TypeError):
    sys.exit("Manifest must declare exactly one matching network and a same-origin graph.")
PY
  ); then
    return 1
  fi
  read -r asset front <<< "$entry"
  probe OPTIONS "$asset" || failed=1
  probe GET "$asset" || return 1
  python3 - "$work/body" "$network" "$front" <<'PY' || return 1
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as graph:
        tools = json.load(graph)["tools"]
    if sum(tool["name"] == sys.argv[3] for tool in tools) != 1:
        raise ValueError
except (ValueError, KeyError, TypeError):
    sys.exit("The published JSON graph does not define the declared front agent.")
print(f"  {sys.argv[2]} resolves to {sys.argv[3]}")
PY
  return "$failed"
}

result=0
for url in "$@"; do
  verify "$url" || result=1
done
exit "$result"
