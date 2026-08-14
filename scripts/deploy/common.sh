#!/usr/bin/env bash

set -euo pipefail

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
env_file="$repo_root/.env.deploy"

parse_deploy_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --env-file)
        env_file=${2:?--env-file requires a path}
        shift 2
        ;;
      *)
        printf '未知参数：%s\n' "$1" >&2
        exit 2
        ;;
    esac
  done
  if [[ "$env_file" != /* ]]; then
    env_file="$repo_root/$env_file"
  fi
}

setting_value() {
  local name=$1
  local value=${!name:-}
  if [[ -z "$value" && -f "$env_file" ]]; then
    value=$(sed -n "s/^${name}=//p" "$env_file" | tail -n 1)
    value=${value#\"}
    value=${value%\"}
    value=${value#\'}
    value=${value%\'}
  fi
  printf '%s\n' "$value"
}

compose() {
  local args=(--project-directory "$repo_root" -f "$repo_root/compose.yaml")
  if [[ -f "$env_file" ]]; then
    args+=(--env-file "$env_file")
  fi
  docker compose "${args[@]}" "$@"
}

validate_deploy() {
  local mode=$1
  command -v docker >/dev/null 2>&1 || {
    printf '未找到 docker 命令。\n' >&2
    exit 1
  }
  docker compose version >/dev/null
  if [[ "$mode" == frontend ]]; then
    # Compose interpolates every service even when only frontend is selected.
    # These placeholders are never used by a running backend container.
    export VISION_WORKBENCH_API_TOKEN=${VISION_WORKBENCH_API_TOKEN:-frontend-only-not-used}
    export VISION_WORKBENCH_DATA_DIR=${VISION_WORKBENCH_DATA_DIR:-$repo_root}
  else
    local token data_dir
    token=$(setting_value VISION_WORKBENCH_API_TOKEN)
    data_dir=$(setting_value VISION_WORKBENCH_DATA_DIR)
    [[ -n "$token" && "$token" != "replace-with-a-long-random-token" ]] || {
      printf '必须在 %s 中设置安全的 VISION_WORKBENCH_API_TOKEN。\n' "$env_file" >&2
      exit 1
    }
    [[ -n "$data_dir" ]] || {
      printf '必须在 %s 中设置 VISION_WORKBENCH_DATA_DIR。\n' "$env_file" >&2
      exit 1
    }
    if [[ "$data_dir" != /* ]]; then
      data_dir="$repo_root/$data_dir"
    fi
    [[ -d "$data_dir" ]] || {
      printf '数据集目录不存在：%s\n' "$data_dir" >&2
      exit 1
    }
  fi
  compose config --quiet
}

deploy() {
  local mode=$1
  shift
  parse_deploy_args "$@"
  validate_deploy "$mode"
  case "$mode" in
    frontend) compose up --build --detach --no-deps frontend ;;
    backend) compose up --build --detach --no-deps backend ;;
    all) compose up --build --detach backend frontend ;;
    *) printf '未知部署模式：%s\n' "$mode" >&2; exit 2 ;;
  esac
  compose ps
}
