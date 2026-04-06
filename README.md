# Disaster Alert System

A centralized method for real-time geographic threat tracking and automated family safety notification. This system continuously monitors environmental APIs (USGS / NASA EONET) and instantly dispatches SMS alerts when an active threat overlaps with a family member's defined radius.

## Key Features

* **Real-Time Monitoring:** Dynamically ingests global environmental disaster feeds.
* **Geospatial Tracking:** Calculates precision distance radiuses to determine active threat zones.
* **Automated SMS Alerts:** Instantly dispatches SMS notifications with personalized tracking web links via Twilio.
* **Bidirectional Safety Verification:** Affected individuals can securely update their status as "Safe" or "Not Safe" through an interactive, offline-capable SMS web link.
* **Admin Dashboard:** Centralized UI to globally track real-time threats, outgoing alerts, and family safety statuses.
* **Secure Tunneled Access:** Fully utilizes an Ngrok static domain for continuous persistent remote accessibility.

## Tech Stack

* **Backend:** Python, Flask, Flask-SQLAlchemy
* **Frontend:** Vanilla HTML/CSS/JS Dashboards
* **Database:** SQLite
* **Communication:** Twilio SMS Gateway (and GSM/Traccar fallback support)
* **APIs Used:** USGS Earthquakes, NASA EONET, ReliefWeb
* **Cloud Infrastructure:** Ngrok for tunneling

## Local Setup

1. Install Python packages:
   ```bash
   pip install -r requirements.txt
   ```
2. Make sure your `.env` file is properly configured with your Twilio keys and Ngrok `PUBLIC_URL`.
3. Start the static Ngrok tunnel:
   ```bash
   ngrok http --domain=your-static-domain.ngrok-free.dev 5000
   ```
4. Run the backend application:
   ```bash
   python app.py
   ```
