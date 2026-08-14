#!/usr/bin/env bash

set -euo pipefail

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
stable_tag='^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'

json_version() {
  node -e 'const fs=require("fs"); console.log(JSON.parse(fs.readFileSync(process.argv[1], "utf8")).version)' "$1"
}

toml_version() {
  awk '
    /^\[/ { in_section = ($0 == "[project]" || $0 == "[package]") }
    in_section && /^version[[:space:]]*=/ {
      value = $0
      sub(/^[^=]*=[[:space:]]*"/, "", value)
      sub(/"[[:space:]]*$/, "", value)
      print value
      exit
    }
  ' "$1"
}

python_package_version() {
  sed -n 's/^__version__[[:space:]]*=[[:space:]]*"\([^"]*\)"/\1/p' "$1" | head -n 1
}

version_from_tag() {
  local tag=$1
  if [[ ! "$tag" =~ $stable_tag ]]; then
    printf '发布标签必须使用 vMAJOR.MINOR.PATCH，例如 v0.1.0\n' >&2
    return 1
  fi
  printf '%s.%s.%s\n' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}"
}

changelog_notes() {
  local version=$1
  local notes
  notes=$(awk -v version="$version" '
    $0 ~ "^## \\[" version "\\]([[:space:]]+-[[:space:]]+[0-9]{4}-[0-9]{2}-[0-9]{2})?[[:space:]]*$" {
      found = 1
      next
    }
    found && ($0 ~ "^## \\[" || $0 ~ "^\\[[^]]+\\]:") { exit }
    found { print }
    END { if (!found) exit 42 }
  ' "$repo_root/CHANGELOG.md") || {
    printf 'CHANGELOG.md 中缺少 [%s] 版本章节\n' "$version" >&2
    return 1
  }
  if [[ -z "${notes//[$' \t\r\n']/}" ]]; then
    printf 'CHANGELOG.md 的 [%s] 版本说明为空\n' "$version" >&2
    return 1
  fi
  printf '%s\n' "$notes"
}

frontend_version=$(json_version "$repo_root/frontend/package.json")

check_release() {
  local tag=${1:-v$frontend_version}
  local expected
  expected=$(version_from_tag "$tag")
  local failed=0
  while IFS='|' read -r path actual; do
    if [[ "$actual" != "$expected" ]]; then
      printf '%s: %s（应为 %s）\n' "$path" "$actual" "$expected" >&2
      failed=1
    fi
  done <<EOF
pyproject.toml|$(toml_version "$repo_root/pyproject.toml")
backend/vision_workbench/__init__.py|$(python_package_version "$repo_root/backend/vision_workbench/__init__.py")
frontend/package.json|$frontend_version
frontend/src-tauri/Cargo.toml|$(toml_version "$repo_root/frontend/src-tauri/Cargo.toml")
frontend/src-tauri/tauri.conf.json|$(json_version "$repo_root/frontend/src-tauri/tauri.conf.json")
EOF
  (( failed == 0 )) || return 1
  changelog_notes "$expected" >/dev/null
  printf 'release metadata ok: v%s\n' "$expected"
}

command=${1:-}
shift || true
case "$command" in
  check)
    check_release "${1:-}"
    ;;
  notes)
    tag=${1:-v$frontend_version}
    [[ $# -eq 0 ]] || shift
    version=$(version_from_tag "$tag")
    output=""
    if [[ ${1:-} == "--output" ]]; then
      output=${2:?--output requires a file path}
    elif [[ $# -gt 0 ]]; then
      printf '未知参数：%s\n' "$1" >&2
      exit 2
    fi
    if [[ -n "$output" ]]; then
      changelog_notes "$version" > "$output"
    else
      changelog_notes "$version"
    fi
    ;;
  *)
    printf 'Usage: %s {check|notes} [vMAJOR.MINOR.PATCH] [--output FILE]\n' "$0" >&2
    exit 2
    ;;
esac
