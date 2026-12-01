"""Create the initial Gitea administrator using an interactive private password."""
import argparse
import getpass
from pathlib import Path
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--docker', default='docker')
parser.add_argument('--username', required=True)
parser.add_argument('--email', required=True)
args = parser.parse_args()
if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,38}', args.username):
    raise SystemExit('Invalid username')
password = getpass.getpass('New administrator password (at least 16 characters): ')
if len(password) < 16 or '\n' in password or '\r' in password:
    raise SystemExit('Password must contain at least 16 characters, with no newlines')
if password != getpass.getpass('Repeat password: '):
    raise SystemExit('Passwords differ')
subprocess.run([args.docker, 'compose', '-f', 'compose.yml', '-f', 'compose.development.yml',
    'exec', '-T', '--user', 'git', 'gitea', 'sh', '-c',
    'IFS= read -r password; exec gitea admin user create --username "$1" --email "$2" --password "$password" --admin --must-change-password=false',
    'sh', args.username, args.email], input=password + '\n', text=True,
    cwd=Path(__file__).resolve().parents[1], check=True)
