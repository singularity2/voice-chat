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
if [ -f .venv/bin/activate ]; then
    source .venv/bin/activate
fi
pip install -e ".[dev]" -q 2>/dev/null
python main.py &
BACKEND_PID=$!

# Wait for backend to be ready (model loading can take 30+ seconds)
echo "Waiting for backend..."
for i in $(seq 1 60); do
    if curl -sf http://localhost:8765/health >/dev/null 2>&1; then
        echo "Backend ready."
        break
    fi
    if ! kill -0 $BACKEND_PID 2>/dev/null; then
        echo "ERROR: Backend process died. Check logs above."
        exit 1
    fi
    sleep 1
done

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
