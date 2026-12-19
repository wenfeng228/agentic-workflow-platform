import os

os.environ["RELAY_MODE"] = "test"
os.environ["RELAY_BEDROCK"] = "off"

from . import settings

globals().update({key: value for key, value in vars(settings).items() if key.isupper()})
