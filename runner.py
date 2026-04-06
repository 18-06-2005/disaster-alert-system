import os, time, subprocess, re

print("Starting Cloudflare tunnel...")
cf = subprocess.Popen('cloudflared.exe tunnel --url http://127.0.0.1:5000', stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)

url = None
t0 = time.time()
while time.time() - t0 < 15:
    line = cf.stderr.readline()
    match = re.search(r'https://[a-zA-Z0-9-]+\.trycloudflare\.com', line)
    if match:
        url = match.group(0)
        break

if url:
    print('Extracting URL:', url)
    with open('.env', 'r') as f:
        c = f.read()
    c = re.sub(r'PUBLIC_URL=.*', f'PUBLIC_URL={url}', c)
    with open('.env', 'w') as f:
        f.write(c)

    print('Starting Flask Server...')
    subprocess.Popen(['.venv\\Scripts\\python.exe', 'app.py'], shell=True)
    print('SUCCESS! The project is running at:', url)
else:
    print('Failed to get Cloudflare URL. Tunnel servers might be busy.')
    cf.kill()
