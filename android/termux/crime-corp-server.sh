#!/data/data/com.termux/files/usr/bin/bash
# Manage the Crime Corp Revival local backend inside Termux.
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PROJECT_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)"
STATE_DIR="${CCR_STATE_DIR:-$HOME/.local/state/crime-corp-revival}"
DATA_DIR="${CCR_DATA_DIR:-$HOME/.local/share/crime-corp-revival}"
PID_FILE="$STATE_DIR/server.pid"
LOG_FILE="$STATE_DIR/server.log"
HOST="127.0.0.1"
PORT="${CCR_PORT:-8000}"

mkdir -p "$STATE_DIR" "$DATA_DIR"

process_is_ours() {
    pid="$1"
    kill -0 "$pid" 2>/dev/null || return 1
    command_line="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    case "$command_line" in
        *"-m backend.server"*) return 0 ;;
        *) return 1 ;;
    esac
}

health_check() {
    python -c 'import urllib.request; r=urllib.request.urlopen("http://127.0.0.1:"+__import__("os").environ.get("CCR_PORT","8000")+"/health", timeout=2); print(r.read().decode())'
}

start_server() {
    if [ -f "$PID_FILE" ]; then
        old_pid="$(cat "$PID_FILE")"
        if process_is_ours "$old_pid"; then
            echo "Crime Corp local backend is already running (PID $old_pid)."
            health_check || true
            return 0
        fi
        rm -f "$PID_FILE"
    fi

    echo "Starting local backend on http://$HOST:$PORT ..."
    (
        cd "$PROJECT_DIR"
        CCR_HOST="$HOST" CCR_PORT="$PORT" \
        CCR_DB_PATH="$DATA_DIR/crime_corp_local.db" \
        nohup python -m backend.server >>"$LOG_FILE" 2>&1 &
        echo $! > "$PID_FILE"
    )

    attempt=0
    while [ "$attempt" -lt 20 ]; do
        pid="$(cat "$PID_FILE" 2>/dev/null || true)"
        if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
            echo "Backend exited during startup. Recent log:"
            tail -n 40 "$LOG_FILE" 2>/dev/null || true
            rm -f "$PID_FILE"
            return 1
        fi
        if CCR_PORT="$PORT" health_check >/dev/null 2>&1; then
            echo "Backend is ready."
            CCR_PORT="$PORT" health_check
            return 0
        fi
        attempt=$((attempt + 1))
        sleep 0.5
    done

    echo "Backend did not become ready. Recent log:"
    tail -n 40 "$LOG_FILE" 2>/dev/null || true
    return 1
}

stop_server() {
    if [ ! -f "$PID_FILE" ]; then
        echo "No backend PID file found; server may already be stopped."
        return 0
    fi
    pid="$(cat "$PID_FILE")"
    if process_is_ours "$pid"; then
        kill "$pid"
        attempt=0
        while kill -0 "$pid" 2>/dev/null && [ "$attempt" -lt 10 ]; do
            sleep 0.5
            attempt=$((attempt + 1))
        done
        if kill -0 "$pid" 2>/dev/null; then
            echo "Server did not stop promptly; leaving PID file for inspection."
            return 1
        fi
        echo "Backend stopped."
    else
        echo "Stored PID is not the Crime Corp backend; not sending a signal."
    fi
    rm -f "$PID_FILE"
}

show_status() {
    if [ -f "$PID_FILE" ] && process_is_ours "$(cat "$PID_FILE")"; then
        echo "Backend process is running (PID $(cat "$PID_FILE"))."
        CCR_PORT="$PORT" health_check
    else
        echo "Backend is not running."
        return 1
    fi
}

case "${1:-}" in
    start) start_server ;;
    stop) stop_server ;;
    restart) stop_server; start_server ;;
    status) show_status ;;
    logs) tail -n 100 "$LOG_FILE" 2>/dev/null || echo "No log file yet." ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|logs}" >&2
        exit 2
        ;;
esac
