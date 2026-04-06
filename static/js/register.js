// register.js — DisasterAlert

function showToast(msg, type = 'info') {
    const icons = { success: 'fa-check-circle', error: 'fa-times-circle', info: 'fa-info-circle' };
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<i class="fas ${icons[type] || icons.info} toast-icon"></i><div class="toast-msg">${msg}</div>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(60px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}

function getCurrentLocation() {
    if (!navigator.geolocation) {
        showToast('Geolocation not supported by your browser', 'error');
        return;
    }
    const btn = document.querySelector('.btn-location');
    if (btn) { btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Detecting...'; btn.disabled = true; }
    document.getElementById('regLocation').value = 'Detecting location...';

    navigator.geolocation.getCurrentPosition(
        async (pos) => {
            const lat = pos.coords.latitude;
            const lon = pos.coords.longitude;
            document.getElementById('regLat').value = lat;
            document.getElementById('regLon').value = lon;
            try {
                const resp = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`);
                const data = await resp.json();
                document.getElementById('regLocation').value = data.display_name || `${lat}, ${lon}`;
            } catch (e) {
                document.getElementById('regLocation').value = `${lat}, ${lon}`;
            }
            if (btn) { btn.innerHTML = '<i class="fas fa-crosshairs"></i> Use My Current Location'; btn.disabled = false; }
            showToast('Location detected!', 'success');
        },
        (err) => {
            document.getElementById('regLocation').value = '';
            if (btn) { btn.innerHTML = '<i class="fas fa-crosshairs"></i> Use My Current Location'; btn.disabled = false; }
            showToast('Could not get location: ' + err.message, 'error');
        }
    );
}

async function handleRegister(event) {
    event.preventDefault();
    const btn = document.getElementById('regBtn');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin" style="margin-right:8px"></i>Creating Account...';

    const name = document.getElementById('regName').value;
    const email = document.getElementById('regEmail').value;
    const password = document.getElementById('regPassword').value;
    const phone = (document.getElementById('regPhone')?.value || '').trim();
    const location = document.getElementById('regLocation').value;
    const lat = parseFloat(document.getElementById('regLat').value);
    const lon = parseFloat(document.getElementById('regLon').value);

    if (isNaN(lat) || isNaN(lon)) {
        showMessage('Please enter valid coordinates or click "Use My Current Location".', 'error');
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-user-plus" style="margin-right:8px"></i>Create Account';
        return;
    }

    try {
        const resp = await fetch('/api/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, email, password, phone, location_name: location, latitude: lat, longitude: lon })
        });
        const result = await resp.json();
        if (resp.ok) {
            showMessage('Account created! Redirecting to login...', 'success');
            showToast('Account created successfully!', 'success');
            setTimeout(() => { window.location.href = '/'; }, 2000);
        } else {
            showMessage('Registration failed: ' + (result.error || 'Unknown error'), 'error');
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-user-plus" style="margin-right:8px"></i>Create Account';
        }
    } catch (e) {
        showMessage('Network error: ' + e.message, 'error');
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-user-plus" style="margin-right:8px"></i>Create Account';
    }
}

function showMessage(text, type) {
    const el = document.getElementById('registerMessage');
    if (!el) return;
    el.textContent = text;
    el.className = 'message ' + type;
}
