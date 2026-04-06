import subprocess, sys, os
r = subprocess.run([sys.executable, 'test_all_steps.py'], capture_output=True, text=True, cwd=os.getcwd())
out = r.stdout + r.stderr
# Write clean output
with open('test_out.txt', 'w', encoding='utf-8') as f:
    f.write(out)
print("Exit:", r.returncode)
print(out)
