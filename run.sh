#!/bin/bash
echo "Starting Disaster Alert System..."
echo ""
echo "Installing dependencies..."
pip install -r requirements.txt
echo ""
echo "Starting Flask server..."
python app.py
