import os

os.environ["APP_ENV"] = "testing"
os.environ["DEBUG"] = "false"
os.environ["JWT_SECRET_KEY"] = "isolated-test-signing-key-with-32-bytes"

from identity_service.identity_service.settings import *  # noqa: F403,E402
