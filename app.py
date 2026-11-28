from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
from functools import wraps
import math

app = Flask(__name__, template_folder='.')
app.secret_key = 'hackathon_secret_2024_mca'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///parking.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# ================= MODELS =================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False)

class ParkingSlot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    slot_number = db.Column(db.String(10), unique=True, nullable=False)
    type = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), default='Free')
    vehicle_number = db.Column(db.String(20), nullable=True)
    entry_time = db.Column(db.DateTime, nullable=True)

class VehicleHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    vehicle_number = db.Column(db.String(20), nullable=False)
    slot_number = db.Column(db.String(10))
    entry_time = db.Column(db.DateTime)
    exit_time = db.Column(db.DateTime)
    charge = db.Column(db.Integer)

# ================= LOGIN SECURITY =================
failed_attempts = {}
blocked_until = {}

def is_blocked(username):
    if username in blocked_until:
        if datetime.now() < blocked_until[username]:
            return True
        else:
            del blocked_until[username]
            failed_attempts[username] = 0
    return False

# ================= HELPERS =================
def calculate_charge(entry_time, exit_time):
    if not entry_time or not exit_time:
        return 0
    diff_seconds = (exit_time - entry_time).total_seconds()
    if diff_seconds < 0:
        diff_seconds = 0
    hours = math.ceil(diff_seconds / 3600)
    if hours <= 0:
        hours = 1
    if hours == 1:
        charge = 20
    else:
        charge = 20 + (hours - 1) * 10
    return min(charge, 100)

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if session.get('role') != role and session.get('role') != 'manager':
                if role == 'manager' and session.get('role') != 'manager':
                    flash('Manager access only', 'error')
                    return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated
    return decorator

# ================= INIT DB =================
def init_db():
    db.create_all()
    if ParkingSlot.query.count() == 0:
        slots = []
        for i in range(1, 6):
            slots.append(ParkingSlot(slot_number=f'C{i}', type='Car', status='Free'))
        for i in range(1, 6):
            slots.append(ParkingSlot(slot_number=f'B{i}', type='Bike', status='Free'))
        db.session.bulk_save_objects(slots)
    if User.query.filter_by(username='attendant').first() is None:
        db.session.add(User(username='attendant', password='attendant123', role='attendant'))
    if User.query.filter_by(username='manager').first() is None:
        db.session.add(User(username='manager', password='manager123', role='manager'))
    db.session.commit()

# ================= ROUTES =================
@app.route('/')
def index():
    if 'user_id' in session:
        if session['role'] == 'manager':
            return redirect(url_for('manager_dashboard'))
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if is_blocked(username):
            remaining = (blocked_until[username] - datetime.now()).seconds // 60 + 1
            flash(f'Account blocked! Try after {remaining} min (3 failed attempts)', 'error')
            return render_template('login.html')
        user = User.query.filter_by(username=username).first()
        if user and user.password == password:
            failed_attempts[username] = 0
            session['user_id'] = user.id
            session['username'] = user.username
            session['role'] = user.role
            flash(f'Welcome {user.username}!', 'success')
            if user.role == 'manager':
                return redirect(url_for('manager_dashboard'))
            return redirect(url_for('dashboard'))
        else:
            failed_attempts[username] = failed_attempts.get(username, 0) + 1
            if failed_attempts[username] >= 3:
                blocked_until[username] = datetime.now() + timedelta(minutes=5)
                flash('3 failed attempts! Blocked for 5 minutes', 'error')
            else:
                left = 3 - failed_attempts[username]
                flash(f'Wrong password! {left} attempts left', 'error')
            return render_template('login.html')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out', 'success')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    parked_vehicles = ParkingSlot.query.filter_by(status='Occupied').all()
    total_slots = ParkingSlot.query.count()
    free_slots = ParkingSlot.query.filter_by(status='Free').count()
    occupied_slots = total_slots - free_slots
    car_free = ParkingSlot.query.filter_by(type='Car', status='Free').count()
    bike_free = ParkingSlot.query.filter_by(type='Bike', status='Free').count()
    return render_template('dashboard.html', parked=parked_vehicles, total=total_slots, free=free_slots, occupied=occupied_slots, car_free=car_free, bike_free=bike_free)

@app.route('/manager')
@login_required
@role_required('manager')
def manager_dashboard():
    parked = ParkingSlot.query.filter_by(status='Occupied').order_by(ParkingSlot.entry_time.desc()).all()
    history = VehicleHistory.query.order_by(VehicleHistory.exit_time.desc()).limit(20).all()
    total = ParkingSlot.query.count()
    occupied = ParkingSlot.query.filter_by(status='Occupied').count()
    today_collection = db.session.query(db.func.sum(VehicleHistory.charge)).filter(db.func.date(VehicleHistory.exit_time) == datetime.now().date()).scalar() or 0
    return render_template('manager.html', parked=parked, history=history, total=total, occupied=occupied, collection=today_collection, now=datetime.now())

@app.route('/slots')
@login_required
def slots_view():
    all_slots = ParkingSlot.query.order_by(ParkingSlot.slot_number).all()
    return render_template('slots.html', slots=all_slots)

@app.route('/entry', methods=['POST'])
@login_required
def vehicle_entry():
    vehicle_number = request.form.get('vehicle_number', '').strip().upper()
    vehicle_type = request.form.get('vehicle_type', '').strip()
    if not vehicle_number or not vehicle_type:
        flash('Vehicle number and type required', 'error')
        return redirect(url_for('dashboard'))
    existing = ParkingSlot.query.filter_by(vehicle_number=vehicle_number, status='Occupied').first()
    if existing:
        flash(f'Vehicle {vehicle_number} already parked at {existing.slot_number}', 'error')
        return redirect(url_for('dashboard'))
    free_slot = ParkingSlot.query.filter_by(type=vehicle_type, status='Free').order_by(ParkingSlot.slot_number).first()
    if not free_slot:
        flash(f'No free {vehicle_type} slots available!', 'error')
        return redirect(url_for('dashboard'))
    free_slot.status = 'Occupied'
    free_slot.vehicle_number = vehicle_number
    free_slot.entry_time = datetime.now()
    db.session.commit()
    flash(f'Vehicle {vehicle_number} allotted slot {free_slot.slot_number}', 'success')
    return redirect(url_for('dashboard'))

@app.route('/exit', methods=['POST'])
@login_required
def vehicle_exit():
    vehicle_number = request.form.get('vehicle_number', '').strip().upper()
    exit_time_str = request.form.get('exit_time', '').strip()
    if not vehicle_number:
        flash('Enter vehicle number for exit', 'error')
        return redirect(url_for('dashboard'))
    slot = ParkingSlot.query.filter_by(vehicle_number=vehicle_number, status='Occupied').first()
    if not slot:
        flash(f'Vehicle {vehicle_number} not found in parking', 'error')
        return redirect(url_for('dashboard'))
    if exit_time_str:
        try:
            exit_time = datetime.strptime(exit_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Invalid exit time format', 'error')
            return redirect(url_for('dashboard'))
    else:
        exit_time = datetime.now()
    charge = calculate_charge(slot.entry_time, exit_time)
    history = VehicleHistory(vehicle_number=vehicle_number, slot_number=slot.slot_number, entry_time=slot.entry_time, exit_time=exit_time, charge=charge)
    db.session.add(history)
    slot.status = 'Free'
    slot.vehicle_number = None
    slot.entry_time = None
    db.session.commit()
    flash(f'Vehicle {vehicle_number} exited from {history.slot_number}. Charge: Rs {charge}', 'success')
    return redirect(url_for('dashboard'))

if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(debug=True, port=5000)
