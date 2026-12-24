#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Starting Voice Assistant (dev mode)..."

# Detect local IP for network access
detect_local_ip() {
    if command -v ip &>/dev/null; then
        ip route get 1.0.0.0 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}' | head -1
    elif command -v ifconfig &>/dev/null; then
        ifconfig | awk '/inet / && !/127\.0\.0\.1/ {print $2}' | head -1
    fi
}

LOCAL_IP="$(detect_local_ip)"

# Regenerate cert if needed (missing, or IP has changed)
CERT_DIR="$SCRIPT_DIR/../frontend/certs"
mkdir -p "$CERT_DIR"

CURRENT_IP=""
if [ -f "$CERT_DIR/cert.pem" ]; then
    CURRENT_IP="$(openssl x509 -in "$CERT_DIR/cert.pem" -noout -text 2>/dev/null \
        | sed -n 's/.*IP Address:\([0-9.]*\).*/\1/p' | head -1)"
fi

if [ -f "$CERT_DIR/cert.pem" ] && [ "$CURRENT_IP" = "$LOCAL_IP" ]; then
    echo "SSL cert OK (IP: $LOCAL_IP)"
else
    echo "Generating SSL cert for localhost and $LOCAL_IP..."
    SAN="DNS:localhost"
    [ -n "$LOCAL_IP" ] && SAN="$SAN,IP:$LOCAL_IP"
    openssl req -x509 -newkey rsa:2048 \
        -keyout "$CERT_DIR/key.pem" -out "$CERT_DIR/cert.pem" \
        -days 365 -nodes -subj "/CN=voice-assistant" \
        -addext "subjectAltName=$SAN" 2>/dev/null
    echo "SSL cert generated."
fi

# Start backend
cd "$SCRIPT_DIR/../backend"
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env from .env.example — edit it with your API keys."
fi
if [ ! -f .venv/bin/activate ]; then
    PYTHON_BIN=""
    for candidate in python3.12 python3.11 python3.13 python3; do
        if command -v "$candidate" &>/dev/null \
            && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
            PYTHON_BIN="$(command -v "$candidate")"
            break
        fi
    done
    if [ -z "$PYTHON_BIN" ]; then
        echo "ERROR: Python 3.11+ is required but was not found. Install it (e.g. 'brew install python@3.12')."
        exit 1
    fi
    echo "Creating backend virtualenv with $PYTHON_BIN..."
    "$PYTHON_BIN" -m venv .venv
fi
source .venv/bin/activate
# Install optional extras required by the providers selected in .env
EXTRAS="dev"
for provider in $(grep -E '^(LLM|STT|TTS)_PROVIDER=' .env | cut -d= -f2 | tr -d '"'"'"' \r'); do
    case "$provider" in
        anthropic|bedrock|groq|kokoro|parakeet) EXTRAS="$EXTRAS,$provider" ;;
        f5) EXTRAS="$EXTRAS,f5-tts" ;;
    esac
done
echo "Installing backend dependencies ([$EXTRAS])..."
if ! pip install -e ".[$EXTRAS]" -q; then
    echo "ERROR: Failed to install backend dependencies."
    exit 1
fi
python main.py &
BACKEND_PID=$!

trap 'kill $BACKEND_PID 2>/dev/null' EXIT

# Wait for backend to be ready (model loading/downloads can take minutes on first run)
echo "Waiting for backend..."
BACKEND_READY=0
for i in $(seq 1 300); do
    if curl -sf http://localhost:8765/health >/dev/null 2>&1; then
        echo "Backend ready."
        BACKEND_READY=1
        break
    fi
    if ! kill -0 $BACKEND_PID 2>/dev/null; then
        echo "ERROR: Backend process died. Check logs above."
        exit 1
    fi
    sleep 1
done
if [ "$BACKEND_READY" != 1 ]; then
    echo "ERROR: Backend did not become ready within 300s."
    exit 1
fi

# Start frontend
cd "$SCRIPT_DIR/../frontend"
npm install --silent
npm run dev &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT

echo ""
echo "Backend:  http://localhost:8765"
echo "Frontend: https://localhost:3000"
if [ -n "$LOCAL_IP" ]; then
    echo ""
    echo "Network:  https://$LOCAL_IP:3000  (accept the self-signed cert warning)"
fi
echo ""
echo "Press Ctrl+C to stop."

wait
