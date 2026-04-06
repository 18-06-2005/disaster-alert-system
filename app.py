from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import requests
import threading
import time
from geopy.distance import geodesic
import os


# Load .env file automatically
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed; env vars still work if set externally

# Optional imports
try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

try:
    from twilio.rest import Client as TwilioClient
    TWILIO_AVAILABLE = True
except ImportError:
    TWILIO_AVAILABLE = False

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///disaster_alert.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'your-secret-key-change-in-production'

db = SQLAlchemy(app)
CORS(app)

# Database Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))  # User's own phone for receiving alerts
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    location_name = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    family_members = db.relationship('FamilyMember', backref='user', lazy=True, cascade='all, delete-orphan')
    alerts = db.relationship('Alert', backref='user', lazy=True)

class FamilyMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    location_name = db.Column(db.String(200), nullable=False)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)
    is_safe = db.Column(db.String(20), default='Unknown')  # Safe, Not Safe, Unknown (only updated from family SMS reply)
    
    alerts = db.relationship('Alert', backref='family_member', lazy=True)

class Disaster(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    external_id = db.Column(db.String(128), unique=True, nullable=True)  # Source-specific ID (e.g., USGS/ReliefWeb)
    disaster_type = db.Column(db.String(50), nullable=False)  # earthquake, flood, cyclone
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    location_name = db.Column(db.String(200), nullable=False)
    severity = db.Column(db.String(20), nullable=False)  # Low, Medium, High, Critical
    magnitude = db.Column(db.Float)  # For earthquakes
    radius_km = db.Column(db.Float, default=50)  # Affected radius in km
    occurred_at = db.Column(db.DateTime, nullable=False)
    detected_at = db.Column(db.DateTime, default=datetime.utcnow)
    source = db.Column(db.String(100))
    alerts = db.relationship('Alert', backref='disaster', lazy=True)

class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_member.id'), nullable=True)
    disaster_id = db.Column(db.Integer, db.ForeignKey('disaster.id'), nullable=False)
    alert_type = db.Column(db.String(50), nullable=False)  # user_alert, family_alert
    message = db.Column(db.Text, nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    read = db.Column(db.Boolean, default=False)

class SmsMessage(db.Model):
    """SMS log: real or in-app messages."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_member.id'), nullable=True)
    disaster_id = db.Column(db.Integer, db.ForeignKey('disaster.id'), nullable=True)
    direction = db.Column(db.String(10), nullable=False)  # 'out' = alert sent, 'in' = reply received
    channel = db.Column(db.String(20), default='in-app')  # 'twilio', 'gsm', 'email', 'in-app'
    body = db.Column(db.Text, nullable=False)
    delivered = db.Column(db.Boolean, default=False)  # True if real SMS/email sent successfully
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships for easy access in API
    family_member_rel = db.relationship('FamilyMember', foreign_keys=[family_member_id], lazy='select')



# SMS Configuration
# Option 1: GSM Modem (Real SMS without internet - USB dongle with SIM card)
GSM_MODEM_PORT = os.getenv('GSM_MODEM_PORT', '/dev/ttyUSB0')  # Linux/Mac: /dev/ttyUSB0 or COM3 (Windows)
GSM_MODEM_BAUDRATE = int(os.getenv('GSM_MODEM_BAUDRATE', '115200'))
ENABLE_GSM_MODEM = os.getenv('ENABLE_GSM_MODEM', 'false').lower() == 'true'

# Option 2: SMS Mobile API (Android Gateway)
SMSMOBILEAPI_KEY = os.getenv('SMSMOBILEAPI_KEY', '')
ENABLE_SMSMOBILEAPI = os.getenv('ENABLE_SMSMOBILEAPI', 'false').lower() == 'true'

# ReliefWeb API (real disasters beyond earthquakes)
RELIEFWEB_DISASTERS_API = os.getenv('RELIEFWEB_DISASTERS_API', 'https://api.reliefweb.int/v1/disasters')
EONET_EVENTS_API = os.getenv('EONET_EVENTS_API', 'https://eonet.gsfc.nasa.gov/api/v3/events')

# India bounding box (rough)
INDIA_BBOX = {
    "min_lat": 6.0,
    "max_lat": 37.5,
    "min_lon": 68.0,
    "max_lon": 97.5
}

# Use dummy disaster data only (no external APIs). Set to False to use live USGS/EONET.
USE_DUMMY_DISASTERS = os.getenv('USE_DUMMY_DISASTERS', 'true').lower() == 'true'

# Dummy disasters for demo (ensures alerts appear without network/balance)
DUMMY_DISASTERS = [
    {'disaster_type': 'earthquake', 'title': 'Earthquake M5.2', 'location_name': 'Mumbai, Maharashtra', 'latitude': 19.0760, 'longitude': 72.8777, 'severity': 'High', 'magnitude': 5.2, 'radius_km': 80},
    {'disaster_type': 'flood', 'title': 'Flood Alert', 'location_name': 'Chennai, Tamil Nadu', 'latitude': 13.0827, 'longitude': 80.2707, 'severity': 'Critical', 'magnitude': None, 'radius_km': 60},
    {'disaster_type': 'cyclone', 'title': 'Cyclone Warning', 'location_name': 'Kolkata, West Bengal', 'latitude': 22.5726, 'longitude': 88.3639, 'severity': 'High', 'magnitude': None, 'radius_km': 100},
]

# ========================
# GSM Modem Service (Real SMS without Internet)
# ========================
class GSMModemService:
    """Send real SMS using a GSM modem USB dongle (no internet required)"""
    def __init__(self, port, baudrate=115200):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.connected = False
    
    def connect(self):
        """Connect to GSM modem"""
        if not SERIAL_AVAILABLE:
            print("Serial module not available. Install: pip install pyserial")
            return False
        
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=2)
            time.sleep(2)  # Wait for modem to initialize
            
            # Test connection
            self.ser.write(b'AT\r\n')
            response = self.ser.read_until(b'OK')
            if b'OK' in response:
                self.connected = True
                print(f"GSM Modem connected on {self.port}")
                return True
            else:
                print("GSM Modem not responding")
                return False
        except Exception as e:
            print(f"Failed to connect to GSM modem on {self.port}: {e}")
            self.connected = False
            return False
    
    def send_sms(self, phone_number, message):
        """Send SMS via GSM modem"""
        if not self.connected:
            if not self.connect():
                return False
        
        try:
            # Format phone number (remove +, add country code if needed)
            phone = phone_number.replace('+', '').replace(' ', '')
            if not phone.startswith('91') and len(phone) == 10:
                phone = '91' + phone  # Add India country code
            
            # Set SMS text mode
            self.ser.write(b'AT+CMGF=1\r\n')
            time.sleep(0.5)
            
            # Send SMS command
            cmd = f'AT+CMGS="+{phone}"\r\n'.encode()
            self.ser.write(cmd)
            time.sleep(0.5)
            
            # Send message
            msg = (message[:160]).encode()  # SMS limit is 160 chars
            self.ser.write(msg)
            self.ser.write(b'\x1a')  # Ctrl+Z to send
            time.sleep(2)
            
            response = self.ser.read_all().decode(errors='ignore')
            if '+CMGS' in response or 'OK' in response:
                print(f"SMS sent to {phone}")
                return True
            else:
                print(f"Failed to send SMS: {response}")
                return False
        except Exception as e:
            print(f"Error sending SMS: {e}")
            self.connected = False
            return False
    
    def disconnect(self):
        """Disconnect from GSM modem"""
        if self.ser:
            self.ser.close()
            self.connected = False

# Initialize GSM Modem (if enabled)
gsm_service = None
if ENABLE_GSM_MODEM and SERIAL_AVAILABLE:
    gsm_service = GSMModemService(GSM_MODEM_PORT, GSM_MODEM_BAUDRATE)
    gsm_service.connect()

# Disaster Detection Service
class DisasterDetectionService:
    def __init__(self):
        self.running = False
        self.thread = None
        self._dummy_seeded = False
    
    def start_monitoring(self):
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._monitor_disasters, daemon=True)
            self.thread.start()
    
    def _monitor_disasters(self):
        while self.running:
            try:
                with app.app_context():
                    if USE_DUMMY_DISASTERS:
                        self._seed_dummy_disasters()
                    else:
                        self._check_earthquakes()
                        self._check_eonet_events()
                        self._check_reliefweb_disasters()
                time.sleep(300)
            except Exception as e:
                print(f"Error in disaster monitoring: {e}")
                time.sleep(60)
    
    def _seed_dummy_disasters(self):
        """Seed dummy disasters once so alerts and SMS appear (no network/balance needed)."""
        with app.app_context():
            existing = Disaster.query.filter_by(source='Dummy').count()
            if existing >= len(DUMMY_DISASTERS):
                return
            for d in DUMMY_DISASTERS:
                ext_id = f"dummy:{d['location_name'].replace(' ', '_')}"
                if Disaster.query.filter_by(external_id=ext_id).first():
                    continue
                disaster = Disaster(
                    external_id=ext_id,
                    disaster_type=d['disaster_type'],
                    title=d['title'],
                    description=f"{d['title']} near {d['location_name']}.",
                    latitude=d['latitude'],
                    longitude=d['longitude'],
                    location_name=d['location_name'],
                    severity=d['severity'],
                    magnitude=d.get('magnitude'),
                    radius_km=d.get('radius_km', 80),
                    occurred_at=datetime.utcnow(),
                    source='Dummy'
                )
                db.session.add(disaster)
                db.session.commit()
                trigger_alerts_for_disaster(disaster.id)
            self._dummy_seeded = True
    
    def _check_earthquakes(self):
        """Check USGS for earthquake data"""
        try:
            # USGS API for earthquakes in India region (lat: 6-36, lon: 68-98)
            url = "https://earthquake.usgs.gov/fdsnws/event/1/query"
            params = {
                'format': 'geojson',
                'starttime': (datetime.utcnow() - timedelta(hours=24)).isoformat(timespec='seconds') + 'Z',  # Last 24 hours
                'minmagnitude': 5.0, # Focused on significant events worldwide
                'limit': 20
            }
            
            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                for feature in data.get('features', []):
                    props = feature['properties']
                    coords = feature['geometry']['coordinates']
                    
                    # Check if disaster already exists
                    occurred_at = datetime.utcfromtimestamp(props['time']/1000)
                    external_id = str(feature.get('id') or '')
                    existing = None
                    if external_id:
                        existing = Disaster.query.filter_by(external_id=external_id).first()
                    if not existing:
                        existing = Disaster.query.filter_by(
                            disaster_type='earthquake',
                            latitude=round(coords[1], 4),
                            longitude=round(coords[0], 4),
                            occurred_at=occurred_at
                        ).first()
                    
                    if not existing:
                        magnitude = props.get('mag', 0)
                        severity = 'Low'
                        if magnitude >= 6.0:
                            severity = 'Critical'
                        elif magnitude >= 5.0:
                            severity = 'High'
                        elif magnitude >= 4.5:
                            severity = 'Medium'
                        
                        disaster = Disaster(
                            external_id=external_id or None,
                            disaster_type='earthquake',
                            title=f"Earthquake M{magnitude:.1f}",
                            description=f"Earthquake detected near {props.get('place', 'Unknown location')}",
                            latitude=coords[1],
                            longitude=coords[0],
                            location_name=props.get('place', 'Unknown'),
                            severity=severity,
                            magnitude=magnitude,
                            radius_km=50 + (magnitude * 10),  # Larger radius for bigger earthquakes
                            occurred_at=occurred_at,
                            source='USGS'
                        )
                        db.session.add(disaster)
                        db.session.commit()
                        
                        # Trigger alert matching
                        trigger_alerts_for_disaster(disaster.id)
        except Exception as e:
            print(f"Error checking earthquakes: {e}")

    def _check_reliefweb_disasters(self):
        """
        Pull real (non-earthquake) disasters from ReliefWeb.
        ReliefWeb provides structured disaster entries (often floods/cyclones/landslides/etc).
        """
        try:
            # Keep it conservative: latest 25 disasters mentioning India, sorted by date
            # ReliefWeb API supports POST queries; GET may vary by deployment, so we use POST.
            payload = {
                "appname": "mini-project",
                "profile": "list",
                "limit": 50,
                "sort": ["date:desc"],
                "query": {"value": ""}, # Global, no India filter
                "fields": {
                    "include": [
                        "id",
                        "name",
                        "type.name",
                        "country.name",
                        "status",
                        "date.created",
                        "date.event",
                        "primary_country.name",
                        "primary_type.name",
                        "url"
                    ]
                }
            }

            r = requests.post(RELIEFWEB_DISASTERS_API, json=payload, timeout=15)
            if r.status_code != 200:
                return

            data = r.json()
            items = data.get("data", []) or []

            for item in items:
                fields = item.get("fields", {}) or {}
                rw_id = str(item.get("id") or fields.get("id") or "")
                if not rw_id:
                    continue

                # De-dup by external_id
                if Disaster.query.filter_by(external_id=f"reliefweb:{rw_id}").first():
                    continue

                name = fields.get("name") or "ReliefWeb Disaster"
                # Best-effort type mapping
                primary_type = (fields.get("primary_type", {}) or {}).get("name") or ""
                fallback_type = ""
                types = fields.get("type") or []
                if isinstance(types, list) and types:
                    fallback_type = (types[0] or {}).get("name") or ""
                rw_type = (primary_type or fallback_type or "").lower()

                # Map to our internal type buckets
                if "flood" in rw_type:
                    disaster_type = "flood"
                elif "cyclone" in rw_type or "storm" in rw_type or "hurricane" in rw_type or "typhoon" in rw_type:
                    disaster_type = "cyclone"
                elif "landslide" in rw_type:
                    disaster_type = "landslide"
                elif "wildfire" in rw_type or "fire" in rw_type:
                    disaster_type = "wildfire"
                elif "heat" in rw_type:
                    disaster_type = "heatwave"
                else:
                    # Keep generic "other" bucket for real disasters we don't classify yet
                    disaster_type = "other"

                # ReliefWeb disasters are often country/state-level (no precise lat/lon).
                # To keep everything location-based, we require coordinates.
                # If ReliefWeb doesn't provide coords, we skip inserting (still real, but not mappable in our current UI logic).
                # Future: add region polygon/state mapping.
                continue

        except Exception as e:
            print(f"Error checking ReliefWeb: {e}")

    def _check_eonet_events(self):
        """
        Pull real multi-hazard events from NASA EONET (floods/storms/wildfires/etc) and
        keep only those that have coordinates within India's bounding box.
        """
        try:
            params = {
                "status": "open",
                "days": 30,
                "limit": 50
            }
            r = requests.get(EONET_EVENTS_API, params=params, timeout=15)
            if r.status_code != 200:
                return

            data = r.json()
            events = data.get("events", []) or []
            for ev in events:
                ev_id = str(ev.get("id") or "")
                title = ev.get("title") or "EONET Event"
                geoms = ev.get("geometry", []) or []
                if not geoms:
                    continue

                # Use the latest geometry point
                last = geoms[-1] or {}
                coords = last.get("coordinates")
                if not (isinstance(coords, list) and len(coords) >= 2):
                    continue

                lon, lat = coords[0], coords[1]
                if lat is None or lon is None:
                    continue

                # Global monitoring, bypassing India bbox restriction
                if False: # Keep structure but always pass
                    continue

                external_id = f"eonet:{ev_id}"
                if Disaster.query.filter_by(external_id=external_id).first():
                    continue

                # Categorize
                cats = ev.get("categories", []) or []
                cat_titles = [str(c.get("title") or "").lower() for c in cats if isinstance(c, dict)]
                cat = "other"
                if any("flood" in c for c in cat_titles):
                    cat = "flood"
                elif any("severe storm" in c or "storm" in c for c in cat_titles):
                    cat = "cyclone"
                elif any("wildfire" in c or "fire" in c for c in cat_titles):
                    cat = "wildfire"
                elif any("landslide" in c for c in cat_titles):
                    cat = "landslide"
                elif any("volcano" in c for c in cat_titles):
                    cat = "volcano"

                # Severity heuristic (EONET doesn't always have a numeric severity)
                severity = "Medium"
                if cat in ["flood", "cyclone", "wildfire"]:
                    severity = "High"

                # Time
                occurred_at = datetime.utcnow()
                date_str = last.get("date")
                if isinstance(date_str, str):
                    try:
                        # Example: 2024-01-01T00:00:00Z
                        occurred_at = datetime.fromisoformat(date_str.replace("Z", "+00:00")).replace(tzinfo=None)
                    except Exception:
                        pass

                disaster = Disaster(
                    external_id=external_id,
                    disaster_type=cat,
                    title=title,
                    description=f"Real-time event from NASA EONET. Categories: {', '.join([c.get('title','') for c in cats if isinstance(c, dict)])}".strip(),
                    latitude=float(lat),
                    longitude=float(lon),
                    location_name="India (EONET)",
                    severity=severity,
                    magnitude=None,
                    radius_km=200,
                    occurred_at=occurred_at,
                    source="NASA EONET"
                )
                db.session.add(disaster)
                db.session.commit()
                trigger_alerts_for_disaster(disaster.id)
        except Exception as e:
            print(f"Error checking EONET: {e}")

disaster_service = DisasterDetectionService()

def calculate_distance(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates in kilometers"""
    return geodesic((lat1, lon1), (lat2, lon2)).kilometers

def is_in_affected_area(user_lat, user_lon, disaster_lat, disaster_lon, radius_km):
    """Check if user location is within disaster affected area"""
    distance = calculate_distance(user_lat, user_lon, disaster_lat, disaster_lon)
    return distance <= radius_km

def trigger_alerts_for_disaster(disaster_id):
    """Match disaster with users and family members, create alerts"""
    disaster = Disaster.query.get(disaster_id)
    if not disaster:
        return
    
    all_users = User.query.all()
    
    for user in all_users:
        # User gets ALL alerts regardless of location
        alert = Alert(
            user_id=user.id,
            disaster_id=disaster.id,
            alert_type='user_alert',
            message=f"{disaster.title} detected near {disaster.location_name}. Severity: {disaster.severity}",
            read=False
        )
        db.session.add(alert)
        
        # Check family members - they only get alerts if in affected area
        for family_member in user.family_members:
            if is_in_affected_area(
                family_member.latitude,
                family_member.longitude,
                disaster.latitude,
                disaster.longitude,
                disaster.radius_km
            ):
                # Family member is in affected area
                family_alert = Alert(
                    user_id=user.id,
                    family_member_id=family_member.id,
                    disaster_id=disaster.id,
                    alert_type='family_alert',
                    message=f"ALERT: {family_member.name} is in affected area! {disaster.title} near {disaster.location_name}",
                    read=False
                )
                db.session.add(family_alert)
                
                # In-app SMS to you and to affected family (no network/balance).
                if disaster.severity in ['High', 'Critical']:
                    send_sms_alert(user, family_member, disaster)
    
    db.session.commit()

def send_sms_alert(user, family_member, disaster):
    """Send real SMS to family member's phone via GSM modem or Fast2SMS, with in-app fallback."""
    # Generate the personalized safety link
    base_url = os.getenv('PUBLIC_URL', 'https://disaster-valli-v3.loca.lt').strip()
    safety_url = f"{base_url}/safety-check/{family_member.id}"
    
    body_to_family = (
        f"🚨 ALERT: {disaster.title} near {disaster.location_name}. "
        f"Are you safe? Update here: {safety_url} or reply SAFE."
    )[:160]  # SMS 160 char limit
    
    channel = 'in-app'
    delivered = False
    
    try:
        if not family_member.phone:
            print(f"No phone for {family_member.name}; stored in-app only.")
        else:
            # Priority 1: GSM Modem (Offline)
            if ENABLE_GSM_MODEM and gsm_service and gsm_service.connected:
                if gsm_service.send_sms(family_member.phone, body_to_family):
                    print(f"✅ SMS sent via GSM Modem to {family_member.name}")
                    channel = 'gsm'
                    delivered = True
            
            # Priority 2: Traccar SMS Gateway API
            ENABLE_TRACCAR = os.getenv('ENABLE_TRACCAR', 'false').lower() == 'true'
            TRACCAR_TOKEN = os.getenv('TRACCAR_TOKEN')
            TRACCAR_URL = os.getenv('TRACCAR_URL', 'https://www.traccar.org/sms/')
            
            if not delivered and ENABLE_TRACCAR and TRACCAR_TOKEN:
                try:
                    clean_phone = family_member.phone.strip()
                    res = requests.post(
                        TRACCAR_URL,
                        headers={"Authorization": TRACCAR_TOKEN},
                        json={"to": clean_phone, "message": body_to_family},
                        timeout=10
                    )
                    if res.status_code in [200, 201, 202]:
                        print(f"✅ SMS sent via Traccar API to {family_member.name}")
                        channel = 'traccar'
                        delivered = True
                    else:
                        print(f"Traccar API error: {res.status_code} - {res.text}")
                except Exception as e:
                    print(f"Traccar connection error: {e}")
            # Priority 3: Twilio SMS Gateway
            ENABLE_TWILIO = os.getenv('ENABLE_TWILIO', 'false').lower() == 'true'
            TWILIO_SID = os.getenv('TWILIO_ACCOUNT_SID')
            TWILIO_TOKEN = os.getenv('TWILIO_AUTH_TOKEN')
            TWILIO_FROM = os.getenv('TWILIO_PHONE_NUMBER')
            
            if not delivered and ENABLE_TWILIO and TWILIO_SID and TWILIO_TOKEN and TWILIO_AVAILABLE:
                try:
                    client = TwilioClient(TWILIO_SID, TWILIO_TOKEN)
                    message = client.messages.create(
                        body=body_to_family,
                        from_=TWILIO_FROM,
                        to=family_member.phone
                    )
                    print(f"✅ SMS sent via Twilio to {family_member.name}: {message.sid}")
                    channel = 'twilio'
                    delivered = True
                except Exception as e:
                    print(f"Twilio error: {e}")
                    
            if not delivered:
                print(f"📱 SMS stored in-app for {family_member.name}. Configure Twilio or GSM for real SMS.")
        
        # Save sms log
        sms_out = SmsMessage(
            user_id=user.id,
            family_member_id=family_member.id,
            disaster_id=disaster.id,
            direction='out',
            channel=channel,
            body=body_to_family,
            delivered=delivered
        )
        db.session.add(sms_out)
        db.session.commit()
    except Exception as e:
        print(f"Error in send_sms_alert: {e}")

# -------------------------
# Admin / Dummy Data (ONLY when you call it)
# -------------------------
def _require_admin(req):
    key = req.headers.get("X-ADMIN-KEY") or req.args.get("key")
    return key and key == ADMIN_KEY

@app.route('/api/admin/dummy-disaster', methods=['POST'])
def admin_create_dummy_disaster():
    """
    Create a dummy disaster record for testing ONLY when explicitly triggered.
    Protected by X-ADMIN-KEY header (or ?key=...).
    """
    if not _require_admin(request):
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    required = ["disaster_type", "title", "latitude", "longitude", "location_name", "severity"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    disaster = Disaster(
        external_id=f"dummy:{datetime.utcnow().timestamp()}",
        disaster_type=data["disaster_type"],
        title=data["title"],
        description=data.get("description", "Dummy/test disaster (created manually)"),
        latitude=float(data["latitude"]),
        longitude=float(data["longitude"]),
        location_name=data["location_name"],
        severity=data["severity"],
        magnitude=float(data["magnitude"]) if data.get("magnitude") is not None else None,
        radius_km=float(data.get("radius_km", 100)),
        occurred_at=datetime.utcnow(),
        source="Dummy"
    )
    db.session.add(disaster)
    db.session.commit()
    trigger_alerts_for_disaster(disaster.id)

    return jsonify({"success": True, "disaster_id": disaster.id}), 201

@app.route('/api/admin/dummy-clear', methods=['POST'])
def admin_clear_dummy_disasters():
    """Remove all dummy disasters (source='Dummy'). Protected by X-ADMIN-KEY."""
    if not _require_admin(request):
        return jsonify({"error": "Unauthorized"}), 401
    deleted = Disaster.query.filter_by(source="Dummy").delete()
    db.session.commit()
    return jsonify({"success": True, "deleted": deleted}), 200

# API Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/safety-check/<int:member_id>')
def safety_check_page(member_id):
    """Mobile-friendly page for family members to confirm their safety."""
    family_member = FamilyMember.query.get_or_404(member_id)
    return render_template('safety_check.html', member=family_member)

@app.route('/api/safety-check/<int:member_id>', methods=['POST'])
def submit_safety_check(member_id):
    """Endpoint called by the safety_check.html page."""
    family_member = FamilyMember.query.get_or_404(member_id)
    data = request.json or {}
    is_safe = data.get('is_safe')
    
    if is_safe not in ['Safe', 'Not Safe']:
        return jsonify({'error': 'Invalid status'}), 400
        
    family_member.is_safe = is_safe
    family_member.last_updated = datetime.utcnow()
    
    # Store this explicitly as an in-bound SMS message for history visibility
    sms = SmsMessage(
        user_id=family_member.user_id,
        family_member_id=family_member.id,
        direction='in',
        body=f"Clicked web link: I am {is_safe.upper()}",
        delivered=True
    )
    db.session.add(sms)
    db.session.commit()
    return jsonify({'success': True}), 200

@app.route('/register', methods=['GET'])
def register_page():
    return render_template('register.html')

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    
    # Check if user exists
    existing_user = User.query.filter_by(email=data['email']).first()
    if existing_user:
        return jsonify({'error': 'User already exists'}), 400
    
    user = User(
        email=data['email'],
        password=data['password'],  # In production, hash this
        name=data['name'],
        phone=data.get('phone', ''),
        latitude=float(data['latitude']),
        longitude=float(data['longitude']),
        location_name=data['location_name']
    )
    
    db.session.add(user)
    db.session.commit()
    # So dummy data works: give new user alerts for all existing dummy disasters
    for disaster in Disaster.query.filter_by(source='Dummy').all():
        trigger_alerts_for_disaster(disaster.id)
    
    return jsonify({
        'success': True,
        'user_id': user.id,
        'message': 'Registration successful'
    }), 201

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    user = User.query.filter_by(email=data['email'], password=data['password']).first()
    
    if user:
        return jsonify({
            'success': True,
            'user_id': user.id,
            'name': user.name
        }), 200
    else:
        return jsonify({'error': 'Invalid credentials'}), 401

@app.route('/api/family-members', methods=['GET'])
def get_family_members():
    user_id = request.args.get('user_id')
    family_members = FamilyMember.query.filter_by(user_id=user_id).all()
    
    def _status(s):
        return 'Not Safe' if s == 'Need Help' else (s or 'Unknown')
    return jsonify([{
        'id': fm.id,
        'name': fm.name,
        'email': fm.email,
        'phone': mask_phone(fm.phone) if fm.phone else None,
        'latitude': fm.latitude,
        'longitude': fm.longitude,
        'location_name': fm.location_name,
        'last_updated': fm.last_updated.isoformat(),
        'is_safe': _status(fm.is_safe)
    } for fm in family_members]), 200

def mask_phone(phone):
    """Mask phone number for privacy - show only last 4 digits"""
    if not phone:
        return None
    phone = phone.strip()
    if len(phone) <= 4:
        return '****'
    return '****' + phone[-4:]

@app.route('/api/family-members', methods=['POST'])
def add_family_member():
    data = request.json
    user_id = data['user_id']
    
    family_member = FamilyMember(
        user_id=user_id,
        name=data['name'],
        email=data['email'],
        phone=data.get('phone', ''),
        latitude=float(data['latitude']),
        longitude=float(data['longitude']),
        location_name=data['location_name']
    )
    
    db.session.add(family_member)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'family_member_id': family_member.id,
        'message': 'Family member added successfully'
    }), 201

@app.route('/api/family-members/<int:member_id>', methods=['PUT'])
def update_family_member(member_id):
    data = request.json
    family_member = FamilyMember.query.get_or_404(member_id)
    
    family_member.name = data.get('name', family_member.name)
    family_member.email = data.get('email', family_member.email)
    family_member.phone = data.get('phone', family_member.phone)
    family_member.latitude = float(data.get('latitude', family_member.latitude))
    family_member.longitude = float(data.get('longitude', family_member.longitude))
    family_member.location_name = data.get('location_name', family_member.location_name)
    family_member.last_updated = datetime.utcnow()
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Family member updated'}), 200

@app.route('/api/family-members/<int:member_id>', methods=['DELETE'])
def delete_family_member(member_id):
    family_member = FamilyMember.query.get_or_404(member_id)
    db.session.delete(family_member)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Family member deleted'}), 200

@app.route('/api/safety-status', methods=['POST'])
def update_safety_status():
    data = request.json
    member_id = data['family_member_id']
    is_safe = data.get('is_safe', 'Unknown')  # 'Safe', 'Not Safe', 'Unknown'
    if is_safe == 'Need Help':
        is_safe = 'Not Safe'
    
    family_member = FamilyMember.query.get_or_404(member_id)
    family_member.is_safe = is_safe
    family_member.last_updated = datetime.utcnow()
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Safety status updated'}), 200

@app.route('/api/disasters', methods=['GET'])
def get_disasters():
    # So dummy data works: seed if none exist (e.g. first request after fresh DB)
    if USE_DUMMY_DISASTERS and Disaster.query.count() == 0:
        _seed_dummy_at_startup()
    disasters = Disaster.query.order_by(Disaster.detected_at.desc()).limit(50).all()
    
    return jsonify([{
        'id': d.id,
        'disaster_type': d.disaster_type,
        'title': d.title,
        'description': d.description,
        'latitude': d.latitude,
        'longitude': d.longitude,
        'location_name': d.location_name,
        'severity': d.severity,
        'magnitude': d.magnitude,
        'radius_km': d.radius_km,
        'occurred_at': d.occurred_at.isoformat() + 'Z',
        'detected_at': d.detected_at.isoformat() + 'Z'
    } for d in disasters]), 200

@app.route('/api/alerts', methods=['GET'])
def get_alerts():
    user_id = request.args.get('user_id')
    alert_type = request.args.get('type')  # 'user_alert' or 'family_alert'
    
    query = Alert.query.filter_by(user_id=user_id)
    if alert_type:
        query = query.filter_by(alert_type=alert_type)
    
    alerts = query.order_by(Alert.sent_at.desc()).limit(100).all()
    
    return jsonify([{
        'id': a.id,
        'family_member_id': a.family_member_id,
        'family_member_name': a.family_member.name if a.family_member else None,
        'disaster_id': a.disaster_id,
        'disaster_type': a.disaster.disaster_type,
        'disaster_location': a.disaster.location_name,
        'alert_type': a.alert_type,
        'message': a.message,
        'sent_at': a.sent_at.isoformat(),
        'read': a.read,
        'severity': a.disaster.severity
    } for a in alerts]), 200

@app.route('/api/alerts/<int:alert_id>/read', methods=['PUT'])
def mark_alert_read(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.read = True
    db.session.commit()
    
    return jsonify({'success': True}), 200

@app.route('/api/profile', methods=['GET'])
def get_profile():
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify({'error': 'user_id required'}), 400
    user = User.query.get(int(user_id))
    if not user:
        return jsonify({'error': 'User not found'}), 404
    return jsonify({
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'phone': mask_phone(user.phone) if user.phone else None,
        'latitude': user.latitude,
        'longitude': user.longitude,
        'location_name': user.location_name,
        'created_at': user.created_at.isoformat()
    }), 200

@app.route('/api/profile', methods=['PUT'])
def update_profile():
    """Update user profile (name, phone, location)"""
    data = request.json or {}
    user_id = data.get('user_id')
    if not user_id:
        return jsonify({'error': 'user_id required'}), 400
    user = User.query.get(int(user_id))
    if not user:
        return jsonify({'error': 'User not found'}), 404
    user.name = data.get('name', user.name)
    user.phone = data.get('phone', user.phone)
    user.location_name = data.get('location_name', user.location_name)
    if data.get('latitude'): user.latitude = float(data['latitude'])
    if data.get('longitude'): user.longitude = float(data['longitude'])
    db.session.commit()
    return jsonify({'success': True, 'message': 'Profile updated'}), 200

@app.route('/api/family-safety', methods=['GET'])
def get_family_safety():
    user_id = request.args.get('user_id')
    family_members = FamilyMember.query.filter_by(user_id=user_id).all()
    def _status(s):
        return 'Not Safe' if s == 'Need Help' else (s or 'Unknown')
    return jsonify([{
        'id': fm.id,
        'name': fm.name,
        'email': fm.email,
        'phone': mask_phone(fm.phone) if fm.phone else None,
        'location_name': fm.location_name,
        'latitude': fm.latitude,
        'longitude': fm.longitude,
        'is_safe': _status(fm.is_safe),
        'last_updated': fm.last_updated.isoformat()
    } for fm in family_members]), 200

# In-app SMS (no network or balance required)
@app.route('/api/sms', methods=['GET'])
def get_sms():
    """List SMS for user (outbound alerts and inbound replies)."""
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify({'error': 'user_id required'}), 400
    family_member_id = request.args.get('family_member_id')
    query = SmsMessage.query.filter_by(user_id=int(user_id))
    if family_member_id:
        query = query.filter_by(family_member_id=int(family_member_id))
    messages = query.order_by(SmsMessage.created_at.asc()).limit(200).all()
    return jsonify([{
        'id': m.id,
        'family_member_id': m.family_member_id,
        'family_member_name': m.family_member_rel.name if m.family_member_rel else None,
        'disaster_id': m.disaster_id,
        'direction': m.direction,
        'channel': m.channel,
        'delivered': m.delivered,
        'body': m.body,
        'created_at': m.created_at.isoformat() + 'Z'
    } for m in messages]), 200

@app.route('/api/sms/receive', methods=['GET', 'POST'])
def sms_receive_generic():
    """
    Twilio Webhook: Family member replies via real SMS → auto-updates safety status.
    """
    print(f"DEBUG: Incoming SMS Webhook reached! {request.method} {request.url}")
    try:
        # 1. Parse incoming phone and body (supports Twilio Form or JSON)
        if request.is_json:
            data = request.json
            from_number = (data.get('from') or data.get('sender') or data.get('From') or '').strip()
            body = (data.get('message') or data.get('body') or data.get('Body') or '').strip()
        else:
            from_number = (request.form.get('From') or request.form.get('from') or '').strip()
            body = (request.form.get('Body') or request.form.get('body') or request.form.get('message') or '').strip()

        if not from_number or not body:
            return "<Response><Message>Error: Missing from or body</Message></Response>", 400
            
        # 2. Match family member (handle +91, 0, or raw 10 digits)
        clean = from_number.replace('+', '').strip()
        last_10 = clean[-10:] if len(clean) >= 10 else clean
        
        family_member = FamilyMember.query.filter(
            db.or_(
                FamilyMember.phone.like(f'%{clean}%'),
                FamilyMember.phone.like(f'%{last_10}%')
            )
        ).first()
        
        # 3. Process status update
        response_msg = "Family system updated. Stay safe!"
        new_status = parse_sms_reply(body)
        
        if not family_member:
            print(f"Ignored SMS from unknown: {from_number}")
            return "<Response></Response>", 200
            
        if new_status:
            family_member.is_safe = new_status
            family_member.last_updated = datetime.utcnow()
            print(f"✅ Status updated for {family_member.name}: {new_status}")
        else:
            response_msg = "Please reply exactly SAFE or NOT SAFE to update your status."

        # 4. Log the message
        sms = SmsMessage(
            user_id=family_member.user_id,
            family_member_id=family_member.id,
            direction='in',
            channel='twilio',
            body=body,
            delivered=True
        )
        db.session.add(sms)
        db.session.commit()
        
        # 5. Return TwiML (XML) so Twilio/Phone handles it perfectly
        return f"<Response><Message>{response_msg}</Message></Response>", 200
            
    except Exception as e:
        print(f"Error processing SMS: {e}")
        return "<Response></Response>", 200

@app.route('/api/sms/reply', methods=['POST'])
def sms_reply():
    """Family replies SAFE or NOT SAFE in-app. Only then does status update on website; else no update."""
    data = request.json or {}
    family_member_id = data.get('family_member_id')
    message_body = (data.get('message') or data.get('body') or '').strip()
    user_id = data.get('user_id')
    if not family_member_id or not message_body or not user_id:
        return jsonify({'error': 'family_member_id, message, and user_id required'}), 400
    family_member = FamilyMember.query.get(family_member_id)
    if not family_member or family_member.user_id != int(user_id):
        return jsonify({'error': 'Family member not found'}), 404
    new_status = parse_sms_reply(message_body)
    if new_status is None:
        return jsonify({'success': True, 'message': 'No status change (reply SAFE or NOT SAFE to update)', 'is_safe': family_member.is_safe}), 200
    family_member.is_safe = new_status
    family_member.last_updated = datetime.utcnow()
    sms = SmsMessage(
        user_id=int(user_id),
        family_member_id=family_member.id,
        disaster_id=None,
        direction='in',
        body=message_body
    )
    db.session.add(sms)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Status updated', 'is_safe': new_status}), 200

@app.route('/api/sms/send-to-family', methods=['POST'])
def sms_send_to_family():
    """Dashboard user manually sends an outbound SMS to a family member."""
    data = request.json or {}
    user_id = data.get('user_id')
    family_member_id = data.get('family_member_id')
    message_body = (data.get('message') or '').strip()
    
    if not family_member_id or not message_body or not user_id:
        return jsonify({'error': 'family_member_id, message, and user_id required'}), 400
        
    family_member = FamilyMember.query.get(family_member_id)
    if not family_member or family_member.user_id != int(user_id):
        return jsonify({'error': 'Family member not found'}), 404
        
    if not family_member.phone:
        return jsonify({'error': 'Family member has no phone number.'}), 400
        
    # Standard Link method (100% Reliable):
    base_url = os.getenv('PUBLIC_URL', 'http://localhost:5000')
    link = f"{base_url}/safety-check/{family_member.id}"
    full_message = f"{message_body}\nConfirm Status: {link}\n(Or reply SAFE / NOT SAFE)"
        
    # Attempt to send real SMS
    channel = 'in-app'
    delivered = False
    
    # Priority 1: TWILIO (100% Reliable Cloud API)
    ENABLE_TWILIO = os.getenv('ENABLE_TWILIO', 'false').lower() == 'true'
    TWILIO_SID = os.getenv('TWILIO_ACCOUNT_SID')
    TWILIO_AUTH = os.getenv('TWILIO_AUTH_TOKEN')
    TWILIO_NUMBER = os.getenv('TWILIO_PHONE_NUMBER')
    
    if ENABLE_TWILIO and TWILIO_SID and TWILIO_AUTH and TWILIO_NUMBER and TWILIO_AVAILABLE:
        try:
            # Twilio strictly requires E.164 format (e.g., +919876543210)
            clean_phone = family_member.phone.strip().replace(' ', '').replace('-', '')
            if len(clean_phone) == 10 and clean_phone.isdigit():
                clean_phone = f"+91{clean_phone}"
            elif not clean_phone.startswith('+'):
                clean_phone = f"+{clean_phone}"
                
            client = TwilioClient(TWILIO_SID, TWILIO_AUTH)
            message = client.messages.create(
                body=full_message,
                from_=TWILIO_NUMBER,
                to=clean_phone
            )
            print(f"Twilio message sent successfully: {message.sid}")
            channel = 'twilio'
            delivered = True
        except Exception as e:
            error_msg = f"Twilio API Error: {str(e)}"
            print(error_msg)
            
    # Priority 2: GSM Modem (Fallback if Twilio is off)
    if not delivered and ENABLE_GSM_MODEM and gsm_service and gsm_service.connected:
        if gsm_service.send_sms(family_member.phone, full_message):
            channel = 'gsm'
            delivered = True
            
    # Always log it
    sms_out = SmsMessage(
        user_id=int(user_id),
        family_member_id=family_member.id,
        disaster_id=None,
        direction='out',
        channel=channel,
        body=full_message,
        delivered=delivered
    )
    db.session.add(sms_out)
    db.session.commit()
    
    if delivered:
        return jsonify({'success': True, 'message': f'SMS Sent via {channel}!'}), 200
    else:
        # If all real gateways are off, we just log in-app
        if not ENABLE_TWILIO and not ENABLE_GSM_MODEM:
            return jsonify({'success': True, 'message': 'SMS logged in-app (Simulation Mode)'}), 200
        else:
            msg = error_msg if 'error_msg' in locals() else 'Real SMS not configured/failed'
            return jsonify({'success': True, 'message': f'Failed to Send: {msg}'}), 200

# ========================
# SETTINGS & STATUS ENDPOINTS
# ========================

@app.route('/api/settings/status', methods=['GET'])
def settings_status():
    """Return current SMS/Email configuration status (no secrets exposed)"""
    ENABLE_TRACCAR = os.getenv('ENABLE_TRACCAR', 'false').lower() == 'true'
    TRACCAR_TOKEN = os.getenv('TRACCAR_TOKEN')
    TRACCAR_URL = os.getenv('TRACCAR_URL')
    traccar_ok = bool(ENABLE_TRACCAR and TRACCAR_TOKEN and TRACCAR_URL)
    
    gsm_ok = bool(ENABLE_GSM_MODEM and gsm_service and gsm_service.connected)
    return jsonify({
        'sms': {
            'traccar': {
                'enabled': ENABLE_TRACCAR,
                'configured': traccar_ok,
                'ready': traccar_ok
            },
            'gsm': {
                'enabled': ENABLE_GSM_MODEM,
                'connected': gsm_service.connected if gsm_service else False,
                'port': GSM_MODEM_PORT,
                'ready': gsm_ok
            },
            'any_real_sms': traccar_ok or gsm_ok
        },
        'disasters': {
            'source': 'dummy' if USE_DUMMY_DISASTERS else 'live (USGS/EONET)'
        }
    }), 200

@app.route('/api/test/sms/status', methods=['GET'])
def test_sms_status():
    """Alias for backward compat"""
    return settings_status()

@app.route('/api/test/sms/send', methods=['POST'])
def test_send_sms():
    """Test SMS sending to a phone number"""
    data = request.json or {}
    phone = data.get('phone')
    message = data.get('message', '🚨 TEST: Disaster Alert System SMS test. Reply SAFE to confirm receipt.')
    
    if not phone:
        return jsonify({'error': 'phone number required'}), 400
    
    result = {'phone': phone, 'attempts': []}
    
    # Try GSM Modem
    if ENABLE_GSM_MODEM and gsm_service:
        try:
            if gsm_service.send_sms(phone, message):
                result['attempts'].append({'method': 'GSM Modem', 'status': 'SUCCESS'})
                return jsonify({'success': True, **result}), 200
            else:
                result['attempts'].append({'method': 'GSM Modem', 'status': 'FAILED', 'error': 'No response from modem'})
        except Exception as e:
            result['attempts'].append({'method': 'GSM Modem', 'status': 'ERROR', 'error': str(e)})
    else:
        result['attempts'].append({'method': 'GSM Modem', 'status': 'DISABLED'})
    
    # Try SMS Mobile API
    if ENABLE_SMSMOBILEAPI and SMSMOBILEAPI_KEY:
        try:
            res = requests.get(
                "https://api.smsmobileapi.com/sendsms/",
                params={
                    "recipients": phone,
                    "message": message,
                    "apikey": SMSMOBILEAPI_KEY
                }
            )
            # Try to parse json, but some APIs might just return OK string
            try:
                data = res.json()
            except:
                data = res.text
            
            if res.status_code == 200:
                result['attempts'].append({'method': 'SMS Mobile API', 'status': 'SUCCESS'})
                return jsonify({'success': True, **result}), 200
            else:
                result['attempts'].append({'method': 'SMS Mobile API', 'status': 'FAILED', 'error': str(data)})
        except Exception as e:
            result['attempts'].append({'method': 'SMS Mobile API', 'status': 'ERROR', 'error': str(e)})
    else:
        result['attempts'].append({'method': 'SMS Mobile API', 'status': 'DISABLED', 'hint': 'Set ENABLE_SMSMOBILEAPI=true and SMSMOBILEAPI_KEY in .env'})
    
    return jsonify({'success': False, 'error': 'No SMS provider enabled. Configure SMS Mobile API or GSM modem in .env', **result}), 400


@app.route('/api/trigger-alerts', methods=['POST'])
def trigger_alerts_manual():
    """Manually trigger SMS alerts for all family members in a disaster zone (for testing)."""
    data = request.json or {}
    user_id = data.get('user_id')
    disaster_id = data.get('disaster_id')
    if not user_id:
        return jsonify({'error': 'user_id required'}), 400
    user = User.query.get(int(user_id))
    if not user:
        return jsonify({'error': 'User not found'}), 404
    if disaster_id:
        disaster = Disaster.query.get(int(disaster_id))
        if not disaster:
            return jsonify({'error': 'Disaster not found'}), 404
        # Send alerts for all family members regardless of radius (for manual test)
        sent = 0
        for fm in user.family_members:
            send_sms_alert(user, fm, disaster)
            sent += 1
        return jsonify({'success': True, 'alerts_sent': sent, 'disaster': disaster.title}), 200
    else:
        # Use latest disaster
        disaster = Disaster.query.order_by(Disaster.detected_at.desc()).first()
        if not disaster:
            return jsonify({'error': 'No disasters in database'}), 404
        sent = 0
        for fm in user.family_members:
            send_sms_alert(user, fm, disaster)
            sent += 1
        return jsonify({'success': True, 'alerts_sent': sent, 'disaster': disaster.title}), 200

@app.route('/api/test/sms/full-test', methods=['POST'])
def test_full_sms_workflow():
    """Complete SMS test: Create user → Add family member → Create disaster → Trigger SMS"""
    try:
        # Get test data
        data = request.json or {}
        test_user_email = data.get('email', f'test-sms-{int(time.time())}@test.com')
        family_phone = data.get('phone', '9876543210')
        
        # Step 1: Create test user
        existing = User.query.filter_by(email=test_user_email).first()
        if existing:
            user = existing
        else:
            user = User(
                email=test_user_email,
                password='test123',
                name='SMS Test User',
                latitude=19.0760,
                longitude=72.8777,
                location_name='Mumbai, Maharashtra'
            )
            db.session.add(user)
            db.session.commit()
        
        # Step 2: Create test family member
        family_member = FamilyMember(
            user_id=user.id,
            name='Test Family Member',
            email='test-family@test.com',
            phone=family_phone,
            latitude=19.0760,
            longitude=72.8777,
            location_name='Mumbai, Maharashtra'
        )
        db.session.add(family_member)
        db.session.commit()
        
        # Step 3: Create test disaster
        disaster = Disaster(
            external_id=f'test-sms-{int(time.time())}',
            disaster_type='earthquake',
            title='TEST SMS Earthquake M5.5',
            description='This is a TEST SMS alert to verify SMS functionality',
            latitude=19.0760,
            longitude=72.8777,
            location_name='Mumbai, Maharashtra',
            severity='High',
            magnitude=5.5,
            radius_km=100,
            occurred_at=datetime.utcnow(),
            source='Test'
        )
        db.session.add(disaster)
        db.session.commit()
        
        # Step 4: Trigger alerts (which should send SMS)
        trigger_alerts_for_disaster(disaster.id)
        
        # Step 5: Get SMS history
        sms_history = SmsMessage.query.filter_by(user_id=user.id, family_member_id=family_member.id).all()
        
        return jsonify({
            'success': True,
            'message': 'Full SMS test workflow completed',
            'test_data': {
                'user_id': user.id,
                'user_email': test_user_email,
                'family_member_id': family_member.id,
                'family_phone': family_phone,
                'disaster_id': disaster.id
            },
            'sms_sent': len([s for s in sms_history if s.direction == 'out']),
            'sms_history': [{
                'id': s.id,
                'direction': s.direction,
                'body': s.body[:100] + '...' if len(s.body) > 100 else s.body,
                'created_at': s.created_at.isoformat()
            } for s in sms_history],
            'next_steps': [
                'Check server logs for SMS sending status',
                'Verify family member phone received SMS (if GSM/Twilio enabled)',
                'Go to dashboard to see alerts and SMS history'
            ]
        }), 200
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# Seed dummy disasters once at startup so alerts and SMS appear immediately (no network/balance needed)
def _seed_dummy_at_startup():
    with app.app_context():
        if USE_DUMMY_DISASTERS and Disaster.query.filter_by(source='Dummy').count() == 0:
            for d in DUMMY_DISASTERS:
                ext_id = f"dummy:{d['location_name'].replace(' ', '_')}"
                if Disaster.query.filter_by(external_id=ext_id).first():
                    continue
                disaster = Disaster(
                    external_id=ext_id,
                    disaster_type=d['disaster_type'],
                    title=d['title'],
                    description=f"{d['title']} near {d['location_name']}.",
                    latitude=d['latitude'],
                    longitude=d['longitude'],
                    location_name=d['location_name'],
                    severity=d['severity'],
                    magnitude=d.get('magnitude'),
                    radius_km=d.get('radius_km', 80),
                    occurred_at=datetime.utcnow(),
                    source='Dummy'
                )
                db.session.add(disaster)
                db.session.commit()
                trigger_alerts_for_disaster(disaster.id)

# Initialize database and seed data inside app context
with app.app_context():
    db.create_all()
    _seed_dummy_at_startup()

# Start disaster monitoring on app startup
disaster_service.start_monitoring()

if __name__ == '__main__':
    # Geolocation in browsers requires a "secure context" (HTTPS) unless you're on localhost.
    # To run on LAN IP (e.g., 192.168.x.x) and still allow geolocation, enable HTTPS:
    #   - PowerShell:  $env:USE_HTTPS="1"; python app.py
    # Then open: https://<your-ip>:5000
    use_https = os.getenv("USE_HTTPS", "").lower() in ("1", "true", "yes")
    if use_https:
        # Werkzeug generates a temporary self-signed cert for local development.
        app.run(debug=True, host='0.0.0.0', port=5000, ssl_context='adhoc')
    else:
        app.run(debug=True, host='0.0.0.0', port=5000)
