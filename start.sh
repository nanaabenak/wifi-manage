#!/bin/bash
# Network Management Platform - Start Script
set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
FRONTEND_DIR="$PROJECT_DIR/frontend"

echo "============================================"
echo "  Network Management Platform - Starting"
echo "============================================"

# Backend setup
echo ""
echo "→ Setting up backend..."
if [ ! -d "$BACKEND_DIR/venv" ]; then
    echo "  Creating virtual environment..."
    python3 -m venv "$BACKEND_DIR/venv"
fi

echo "  Installing Python dependencies..."
"$BACKEND_DIR/venv/bin/pip" install -q -r "$BACKEND_DIR/requirements.txt"

# Frontend setup
echo ""
echo "→ Setting up frontend..."
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo "  Installing npm dependencies..."
    npm install --prefix "$FRONTEND_DIR" --silent
fi

# Start servers
echo ""
echo "→ Starting backend (port 8000)..."
"$BACKEND_DIR/venv/bin/uvicorn" app.main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!

echo "→ Starting frontend (port 5173)..."
npm run dev --prefix "$FRONTEND_DIR" -- --host 0.0.0.0 &
FRONTEND_PID=$!

echo ""
echo "============================================"
echo "  ✓ Backend:  http://localhost:8000"
echo "  ✓ Frontend: http://localhost:5173"
echo "  ✓ API Docs: http://localhost:8000/docs"
echo ""
echo "  Default login: admin / admin123"
echo "============================================"

# Wait for either process
trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT
wait
