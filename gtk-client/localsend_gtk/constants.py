"""Protocol and application-wide constants.

Values mirror the official LocalSend protocol v2.1, as implemented by the
Rust `core` crate (see packages/core/src/http and packages/core/src/model
in the localsend/localsend repository) and by the reference Flutter app
(packages/localsend_isolates/lib/constants.dart).
"""

APP_ID = "org.localsend.gtk"
APP_NAME = "LocalSend"

PROTOCOL_VERSION = "2.1"

# UDP multicast discovery + default HTTP(S) server port.
DEFAULT_PORT = 53317

# 224.0.0.0/24 is used (instead of a more specific address) because some
# Android devices can only receive UDP multicast on that range.
DEFAULT_MULTICAST_GROUP = "224.0.0.167"

# How often we (re-)send an announcement on the multicast group.
ANNOUNCE_INTERVAL_SECONDS = 5

# How long a discovered device is kept in the list without a fresh announce.
DEVICE_TIMEOUT_SECONDS = 16

API_PREFIX = "/api/localsend/v2"

DEVICE_TYPE_DESKTOP = "desktop"
DEVICE_TYPE_MOBILE = "mobile"
DEVICE_TYPE_WEB = "web"
DEVICE_TYPE_HEADLESS = "headless"
DEVICE_TYPE_SERVER = "server"

PROTOCOL_HTTP = "http"
PROTOCOL_HTTPS = "https"

TEXT_MIME_TYPE = "text/plain"

CONFIG_DIR_NAME = "localsend-gtk"
