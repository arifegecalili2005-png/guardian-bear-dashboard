"""Laptop: copy to settings.py and fill in. Cloud: put the same names in the app Secrets. Never push keys."""

# IoT Hub host name and the device id
IOTHUB_HOST = "guardian-bear-hub.azure-devices.net"
DEVICE_ID = "guardian-bear-01"

# Portal -> IoT Hub -> Security settings -> Shared access policies -> "service"
# (service = can talk to devices but cannot create/delete them: least privilege)
SERVICE_POLICY_NAME = "service"
SERVICE_POLICY_KEY = "paste-primary-key-here"

# Portal -> IoT Hub -> Hub settings -> Built-in endpoints ->
# "Event Hub-compatible endpoint" (starts with Endpoint=sb://...)
EVENTHUB_CONN_STR = "Endpoint=sb://...;SharedAccessKeyName=service;SharedAccessKey=...;EntityPath=..."
# Make your own consumer group "dashboard" on the same page (do not share $Default)
CONSUMER_GROUP = "dashboard"

# Phone notifications via ntfy.sh: install the ntfy app, subscribe to this topic.
# Anyone who knows the topic name can read it -> use a long random name and
# never put personal data in the notification text.
NTFY_TOPIC = "guardian-bear-CHANGE-ME-7f3k9q"

# Watchdog: notify when no message arrives for this many seconds
OFFLINE_AFTER_S = 120
# Do not repeat the same alert type more often than this
ALERT_REPEAT_S = 300

DB_PATH = "telemetry.db"
