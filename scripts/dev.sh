#!/bin/bash
set -e

echo "Starting Voice Assistant (dev mode)..."

# Start backend
cd "$(dirname "$0")/../backend"
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env from .env.example — edit it with your API keys."
fi
pip install -e ".[dev]" -q
python main.py &
BACKEND_PID=$!

# Start frontend
cd ../frontend
npm install --silent
npm run dev &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT

echo ""
echo "Backend:  http://localhost:8765"
echo "Frontend: http://localhost:3000"
echo ""
echo "Press Ctrl+C to stop."

wait
