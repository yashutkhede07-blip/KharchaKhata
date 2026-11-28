import os
import sys
import subprocess
from pathlib import Path
import pytest


def test_missing_django_secret_key_raises_improperly_configured():
    """
    Item 1: Verify that missing DJANGO_SECRET_KEY raises ImproperlyConfigured at startup
    and never falls back to an insecure default key.
    """
    code = """
import os, sys, pathlib
# Mock exists on .env path to ensure no local .env is loaded
orig_exists = pathlib.Path.exists
pathlib.Path.exists = lambda self: False if str(self).endswith('.env') else orig_exists(self)

if 'DJANGO_SECRET_KEY' in os.environ:
    del os.environ['DJANGO_SECRET_KEY']

from django.core.exceptions import ImproperlyConfigured
try:
    import smokerkhata.settings
    sys.exit(0)
except ImproperlyConfigured as e:
    if 'DJANGO_SECRET_KEY' in str(e):
        sys.exit(42)
    sys.exit(1)
"""
    backend_dir = Path(__file__).resolve().parent.parent
    clean_env = {k: v for k, v in os.environ.items() if k != 'DJANGO_SECRET_KEY'}
    res = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=str(backend_dir), env=clean_env)
    assert res.returncode == 42, f"Expected exit code 42 (ImproperlyConfigured for DJANGO_SECRET_KEY), got {res.returncode}. Stderr: {res.stderr}"


def test_missing_allowed_hosts_raises_improperly_configured():
    """
    Item 1: Verify that missing ALLOWED_HOSTS raises ImproperlyConfigured at startup
    and never falls back to ['*'].
    """
    code = """
import os, sys, pathlib
orig_exists = pathlib.Path.exists
pathlib.Path.exists = lambda self: False if str(self).endswith('.env') else orig_exists(self)

os.environ['DJANGO_SECRET_KEY'] = 'test-mandatory-secret-key-12345'
if 'ALLOWED_HOSTS' in os.environ:
    del os.environ['ALLOWED_HOSTS']

from django.core.exceptions import ImproperlyConfigured
try:
    import smokerkhata.settings
    sys.exit(0)
except ImproperlyConfigured as e:
    if 'ALLOWED_HOSTS' in str(e):
        sys.exit(43)
    sys.exit(1)
"""
    backend_dir = Path(__file__).resolve().parent.parent
    clean_env = {k: v for k, v in os.environ.items() if k != 'ALLOWED_HOSTS'}
    clean_env['DJANGO_SECRET_KEY'] = 'test-mandatory-secret-key-12345'
    res = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=str(backend_dir), env=clean_env)
    assert res.returncode == 43, f"Expected exit code 43 (ImproperlyConfigured for ALLOWED_HOSTS), got {res.returncode}. Stderr: {res.stderr}"


def test_valid_env_loads_settings_correctly():
    """
    Item 1: Verify that providing DJANGO_SECRET_KEY and ALLOWED_HOSTS successfully loads.
    """
    code = """
import os, sys, pathlib
orig_exists = pathlib.Path.exists
pathlib.Path.exists = lambda self: False if str(self).endswith('.env') else orig_exists(self)

os.environ['DJANGO_SECRET_KEY'] = 'valid-secret-key-for-test-purposes'
os.environ['ALLOWED_HOSTS'] = 'localhost,127.0.0.1,api.smokerkhata.com'

import smokerkhata.settings as s
assert s.SECRET_KEY == 'valid-secret-key-for-test-purposes'
assert s.ALLOWED_HOSTS == ['localhost', '127.0.0.1', 'api.smokerkhata.com']
sys.exit(0)
"""
    backend_dir = Path(__file__).resolve().parent.parent
    res = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=str(backend_dir))
    assert res.returncode == 0, f"Expected exit code 0, got {res.returncode}. Stderr: {res.stderr}"
