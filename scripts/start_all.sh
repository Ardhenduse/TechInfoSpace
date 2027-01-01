#!/usr/bin/env bash
# Start all 3 TechInfoSpace applications in one tabbed Linux terminal window.
#
# Launches:
#   1. FastAPI Backend (uvicorn on :8000)
#   2. AI Engine Brokerless Outbox Indexing Worker
#   3. Next.js Frontend (tech-info-space-web on :3000)
#
# Supports gnome-terminal (default tabbed window), xfce4-terminal, konsole,
# kitty, tilix, and tmux (as a fallback for headless environments).
# Start all 3 apps in 3 tabs
#./scripts/start_all.sh

# Also start Qdrant and/or Docling containers first
#./scripts/start_all.sh --with-qdrant --with-docling

# Disable uvicorn auto-reload
#./scripts/start_all.sh --no-reload

# Start optional ChromaDB container too
#./scripts/start_all.sh --with-chroma

set -euo pipefail

NO_RELOAD=false
WITH_QDRANT=false
WITH_DOCLING=false
WITH_CHROMA=false

usage() {
  cat <<'EOF'
Usage: ./scripts/start_all.sh [OPTIONS]

Start all 3 TechInfoSpace applications in separate tabs of a single terminal window.

Options:
  --no-reload     Disable uvicorn --reload on the FastAPI backend
  --with-qdrant   Start Qdrant container via Docker Compose first
  --with-docling  Start Docling HTTP server container via Docker Compose first
  --with-chroma   Start optional ChromaDB container via Docker Compose first
  -h, --help      Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-reload)
      NO_RELOAD=true
      shift
      ;;
    --with-qdrant)
      WITH_QDRANT=true
      shift
      ;;
    --with-docling)
      WITH_DOCLING=true
      shift
      ;;
    --with-chroma)
      WITH_CHROMA=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKEND_DIR="${ROOT_DIR}/backend"
FRONTEND_DIR="${ROOT_DIR}/frontend/tech-info-space-web"
VENV_PYTHON="${ROOT_DIR}/.venv/bin/python"
VENV_UVICORN="${ROOT_DIR}/.venv/bin/uvicorn"
ENV_FILE="${ROOT_DIR}/.env"

if [[ ! -x "${VENV_PYTHON}" ]]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: 'python3' not found in PATH. Install Python 3 first." >&2
    exit 1
  fi
  SYSTEM_PYTHON="$(command -v python3)"
  echo "Creating Python virtual environment at '.venv' using ${SYSTEM_PYTHON} ($(${SYSTEM_PYTHON} --version))..."
  if command -v uv >/dev/null 2>&1; then
    uv venv --python "${SYSTEM_PYTHON}" "${ROOT_DIR}/.venv"
  else
    "${SYSTEM_PYTHON}" -m venv "${ROOT_DIR}/.venv"
  fi
fi

if [[ ! -x "${VENV_UVICORN}" ]]; then
  echo "Installing ai-engine and backend dependencies into '.venv'..."
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "${VENV_PYTHON}" -e "${ROOT_DIR}/ai-engine" -e "${ROOT_DIR}/backend[dev]"
  else
    "${VENV_PYTHON}" -m pip install --upgrade pip
    "${VENV_PYTHON}" -m pip install -e "${ROOT_DIR}/ai-engine" -e "${ROOT_DIR}/backend[dev]"
  fi
fi

if [[ ! -d "${FRONTEND_DIR}" ]]; then
  echo "ERROR: Frontend directory not found at '${FRONTEND_DIR}'." >&2
  exit 1
fi

if [[ ! -d "${FRONTEND_DIR}/node_modules" ]]; then
  echo "WARNING: Frontend node_modules not found. Run 'npm install --legacy-peer-deps' inside '${FRONTEND_DIR}' first." >&2
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  if [[ -f "${ROOT_DIR}/.env.example" ]]; then
    cp "${ROOT_DIR}/.env.example" "${ENV_FILE}"
    echo "Created '${ENV_FILE}' from '.env.example'. Review credentials (PostgreSQL, JWT_SECRET_KEY, etc.) before use."
  else
    echo "WARNING: Root .env file not found at '${ENV_FILE}' and '.env.example' is missing." >&2
  fi
fi

if [[ "${WITH_QDRANT}" == true ]]; then
  echo "Starting Qdrant vector store container via Docker Compose..."
  (cd "${ROOT_DIR}" && docker compose up -d qdrant)
fi

if [[ "${WITH_DOCLING}" == true ]]; then
  echo "Starting Docling HTTP server container via Docker Compose..."
  (cd "${ROOT_DIR}" && docker compose up -d docling)
fi

if [[ "${WITH_CHROMA}" == true ]]; then
  echo "Starting optional ChromaDB container via Docker Compose..."
  (cd "${ROOT_DIR}" && docker compose --profile chroma up -d chromadb)
fi

RELOAD_FLAG=""
if [[ "${NO_RELOAD}" == false ]]; then
  RELOAD_FLAG=" --reload"
fi

TAB_DIR="${XDG_RUNTIME_DIR:-/tmp}/techinfospace-tabs-$(id -u)"
mkdir -p "${TAB_DIR}"
chmod 700 "${TAB_DIR}"

write_tab_script() {
  local path="$1"
  local title="$2"
  local color_code="$3"
  local banner="$4"
  local workdir="$5"
  local cmd="$6"

  local q_title q_banner q_workdir
  printf -v q_title '%q' "${title}"
  printf -v q_banner '%q' "${banner}"
  printf -v q_workdir '%q' "${workdir}"

  cat >"${path}" <<EOF
#!/usr/bin/env bash
printf '\033]0;%s\007' ${q_title}
cd ${q_workdir}
printf '\033[${color_code}m%s\033[0m\n' ${q_banner}
${cmd}
exec bash
EOF
  chmod +x "${path}"
}

TITLE_BACKEND="Backend (:8000)"
TITLE_WORKER="AI Outbox Worker"
TITLE_FRONTEND="Frontend (:3000)"

SCRIPT_BACKEND="${TAB_DIR}/backend.sh"
SCRIPT_WORKER="${TAB_DIR}/worker.sh"
SCRIPT_FRONTEND="${TAB_DIR}/frontend.sh"

printf -v Q_UVICORN '%q' "${VENV_UVICORN}"
printf -v Q_PYTHON '%q' "${VENV_PYTHON}"

write_tab_script \
  "${SCRIPT_BACKEND}" \
  "${TITLE_BACKEND}" "1;36" \
  "Starting TechInfoSpace FastAPI Backend on http://localhost:8000 ..." \
  "${BACKEND_DIR}" \
  "${Q_UVICORN} app.main:app --host 0.0.0.0 --port 8000${RELOAD_FLAG}"

write_tab_script \
  "${SCRIPT_WORKER}" \
  "${TITLE_WORKER}" "1;33" \
  "Starting TechInfoSpace AI Outbox Indexing Worker ..." \
  "${ROOT_DIR}" \
  "${Q_PYTHON} -m ai_engine.workers.outbox_worker"

write_tab_script \
  "${SCRIPT_FRONTEND}" \
  "${TITLE_FRONTEND}" "1;32" \
  "Starting TechInfoSpace Next.js Frontend on http://localhost:3000 ..." \
  "${FRONTEND_DIR}" \
  "npm run dev"

launch_gui() {
  if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
    return 1
  fi

  if command -v gnome-terminal >/dev/null 2>&1; then
    echo "Launching all 3 TechInfoSpace services in gnome-terminal (3 tabs)..."
    gnome-terminal --window --title="${TITLE_BACKEND}" --working-directory="${BACKEND_DIR}" -- "${SCRIPT_BACKEND}"
    sleep 0.3
    gnome-terminal --tab --title="${TITLE_WORKER}" --working-directory="${ROOT_DIR}" -- "${SCRIPT_WORKER}"
    gnome-terminal --tab --title="${TITLE_FRONTEND}" --working-directory="${FRONTEND_DIR}" -- "${SCRIPT_FRONTEND}"
    return 0
  fi

  if command -v xfce4-terminal >/dev/null 2>&1; then
    echo "Launching all 3 TechInfoSpace services in xfce4-terminal (3 tabs)..."
    xfce4-terminal \
      --title="${TITLE_BACKEND}" --working-directory="${BACKEND_DIR}" --command="${SCRIPT_BACKEND}" \
      --tab --title="${TITLE_WORKER}" --working-directory="${ROOT_DIR}" --command="${SCRIPT_WORKER}" \
      --tab --title="${TITLE_FRONTEND}" --working-directory="${FRONTEND_DIR}" --command="${SCRIPT_FRONTEND}" >/dev/null 2>&1 &
    return 0
  fi

  if command -v konsole >/dev/null 2>&1; then
    echo "Launching all 3 TechInfoSpace services in konsole (3 tabs)..."
    local tab_file="${TAB_DIR}/konsole.tabs"
    cat >"${tab_file}" <<EOF
title: ${TITLE_BACKEND};; workdir: ${BACKEND_DIR};; command: ${SCRIPT_BACKEND}
title: ${TITLE_WORKER};; workdir: ${ROOT_DIR};; command: ${SCRIPT_WORKER}
title: ${TITLE_FRONTEND};; workdir: ${FRONTEND_DIR};; command: ${SCRIPT_FRONTEND}
EOF
    konsole --tabs-from-file "${tab_file}" >/dev/null 2>&1 &
    return 0
  fi

  if command -v kitty >/dev/null 2>&1; then
    echo "Launching all 3 TechInfoSpace services in kitty (3 tabs)..."
    local session_file="${TAB_DIR}/kitty.session"
    cat >"${session_file}" <<EOF
new_tab ${TITLE_BACKEND}
cd ${BACKEND_DIR}
launch ${SCRIPT_BACKEND}

new_tab ${TITLE_WORKER}
cd ${ROOT_DIR}
launch ${SCRIPT_WORKER}

new_tab ${TITLE_FRONTEND}
cd ${FRONTEND_DIR}
launch ${SCRIPT_FRONTEND}
EOF
    kitty --session "${session_file}" >/dev/null 2>&1 &
    return 0
  fi

  if command -v tilix >/dev/null 2>&1; then
    echo "Launching all 3 TechInfoSpace services in tilix (3 separate windows/sessions)..."
    tilix -w "${BACKEND_DIR}" -t "${TITLE_BACKEND}" -e "${SCRIPT_BACKEND}" >/dev/null 2>&1 &
    tilix -w "${ROOT_DIR}" -t "${TITLE_WORKER}" -e "${SCRIPT_WORKER}" >/dev/null 2>&1 &
    tilix -w "${FRONTEND_DIR}" -t "${TITLE_FRONTEND}" -e "${SCRIPT_FRONTEND}" >/dev/null 2>&1 &
    return 0
  fi

  return 1
}

if ! launch_gui; then
  if command -v tmux >/dev/null 2>&1; then
    SESSION="techinfospace"
    echo "No GUI tabbed terminal available; launching 3 windows in tmux session '${SESSION}'..."
    tmux kill-session -t "${SESSION}" >/dev/null 2>&1 || true
    tmux new-session -d -s "${SESSION}" -n "${TITLE_BACKEND}" -c "${BACKEND_DIR}" "${SCRIPT_BACKEND}"
    tmux new-window -t "${SESSION}" -n "${TITLE_WORKER}" -c "${ROOT_DIR}" "${SCRIPT_WORKER}"
    tmux new-window -t "${SESSION}" -n "${TITLE_FRONTEND}" -c "${FRONTEND_DIR}" "${SCRIPT_FRONTEND}"
    tmux select-window -t "${SESSION}:0"
    echo "Attach with: tmux attach -t ${SESSION}"
  else
    echo "ERROR: No supported terminal emulator (gnome-terminal, xfce4-terminal, konsole, kitty, tilix, or tmux) found." >&2
    exit 1
  fi
fi

echo ""
echo "TechInfoSpace services started:"
echo "  - Tab 1 (Backend)  : http://localhost:8000/docs  |  http://localhost:8000/metrics"
echo "  - Tab 2 (AI Worker): PostgreSQL outbox consumer (working dir: ${ROOT_DIR})"
echo "  - Tab 3 (Frontend) : http://localhost:3000"
echo "  - Qdrant Dashboard : http://localhost:6333/dashboard (if running)"