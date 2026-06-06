# WiFi Optimizer

An AI-powered WiFi network monitoring and optimization platform. Analyzes network performance, detects devices, predicts signal quality using machine learning, and sends real-time alerts.

## Tech Stack
- Backend: Python Flask + Flask-SocketIO (real-time)
- Machine Learning: scikit-learn, XGBoost (Random Forest, Linear, XGBoost models)
- Database: MySQL
- Frontend: HTML, CSS, JavaScript (live dashboard + charts)
- Containerization: Docker + Docker Compose

## Features
- Real-time WiFi signal and bandwidth monitoring
- ML-based network quality prediction (multiple trained models)
- Device detection and management
- Speed testing and network diagnostics
- Email and SMS alerts for disconnects, new devices, and AI warnings
- User authentication and per-user router profiles

## Quick Start

```bash
cp .env.example .env
docker compose up -d --build
echo "README created"
README 
"
cd ~/Desktop/wifi-optimizer-clean && git add -A && git status
cd ~/Desktop/wifi-optimizer-clean && cat > README.md << 'EOF'
# WiFi Optimizer

An AI-powered WiFi network monitoring and optimization platform. Analyzes network performance, detects devices, predicts signal quality using machine learning, and sends real-time alerts.

## Tech Stack
- Backend: Python Flask + Flask-SocketIO (real-time)
- Machine Learning: scikit-learn, XGBoost (Random Forest, Linear, XGBoost models)
- Database: MySQL
- Frontend: HTML, CSS, JavaScript (live dashboard + charts)
- Containerization: Docker + Docker Compose

## Features
- Real-time WiFi signal and bandwidth monitoring
- ML-based network quality prediction (multiple trained models)
- Device detection and management
- Speed testing and network diagnostics
- Email and SMS alerts for disconnects, new devices, and AI warnings
- User authentication and per-user router profiles

## Quick Start

```bash
cp .env.example .env
docker compose up -d --build
```

Then open: http://localhost:5000

## Environment Variables

| Variable | Description |
|----------|-------------|
| SECRET_KEY | Flask session secret key |
| DB_PASSWORD | MySQL database password |
| EMAIL_SENDER | Gmail address for alerts |
| EMAIL_PASSWORD | Gmail app password |

## Note
This is a portfolio/academic project. ML models are pre-trained and included. Runtime data (device logs, scan results) is excluded for privacy.
