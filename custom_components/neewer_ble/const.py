"""Constants for the Neewer BLE integration."""

DOMAIN = "neewer_ble"

# BLE Service and Characteristic UUIDs
# Neewer uses a custom GATT service for light control
NEEWER_SERVICE_UUID = "69400001-b5a3-f393-e0a9-e50e24dcca99"
NEEWER_WRITE_CHARACTERISTIC_UUID = "69400002-b5a3-f393-e0a9-e50e24dcca99"
NEEWER_NOTIFY_CHARACTERISTIC_UUID = "69400003-b5a3-f393-e0a9-e50e24dcca99"

# Supported light models with their specifications
# Format based on NeewerLite-Python:
#   "model_code": {
#       "name": str,
#       "rgb": bool,                    # Supports HSI/RGB mode
#       "cct_range": (min_k, max_k),    # Color temperature range
#       "cct_only": bool,               # True = use separate 0x82/0x83 commands (old CCT-only lights)
#       "light_type": int,              # 0=standard, 1=infinity, 2=infinity-hybrid
#   }
#
# Light types per NeewerLite-Python:
#   0 = Old-style: CCT uses [0x78, 0x87, 0x02, bri, temp] (5 bytes, no GM)
#   1 = Infinity: Full infinity protocol with MAC address embedded
#   2 = Infinity-hybrid: CCT uses [0x78, 0x87, 0x03, bri, temp, GM] (6 bytes with GM)

SUPPORTED_MODELS = {
    # MS Series (COB lights) - Infinity protocol
    "MS150B": {
        "name": "MS150B",
        "rgb": False,
        "cct_range": (2700, 6500),
        "cct_only": False,
        "light_type": 1,
    },
    "20220035": {"name": "MS150B", "rgb": False, "cct_range": (2700, 6500), "cct_only": False, "light_type": 1},
    "20230080": {"name": "MS60C", "rgb": True, "cct_range": (2700, 6500), "cct_only": False, "light_type": 1},

    # MS150C ignores the standard CCT command; Infinity confirmed on hardware by its
    # owner in darinlarimore/neewer-ble-homeassistant#19.
    "20250031": {"name": "MS150C", "rgb": True, "cct_range": (2700, 6500), "cct_only": False, "light_type": 1},

    # Infinity RGB panels
    "20220016": {
        "name": "PL60C",
        "rgb": True,
        "cct_range": (2500, 10000),
        "cct_only": False,
        "light_type": 1,
    },
    "PL60C": {"name": "PL60C", "rgb": True, "cct_range": (2500, 10000), "cct_only": False, "light_type": 1},
    # AP150C advertises product code 20240075 rather than its model name.
    "20240075": {
        "name": "AP150C",
        "rgb": True,
        "cct_range": (2500, 10000),
        "cct_only": False,
        "light_type": 1,
    },
    "AP150C": {
        "name": "AP150C",
        "rgb": True,
        "cct_range": (2500, 10000),
        "cct_only": False,
        "light_type": 1,
    },

    # Product code 20240073: NeewerLite lists it as an Infinity SL90 (2500-10000 K).
    "20240073": {"name": "SL90 Pro", "rgb": True, "cct_range": (2500, 10000), "cct_only": False, "light_type": 1},

    # RGB Panel lights - Standard protocol (type 0)
    "RGB450": {"name": "RGB450", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB660PRO": {"name": "RGB660 PRO", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB660": {"name": "RGB660", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB480": {"name": "RGB480", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB530": {"name": "RGB530", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB530PRO": {"name": "RGB530 PRO", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB176": {"name": "RGB176", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "RGB960": {"name": "RGB960", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},

    # Extended legacy protocol (CCT includes a green-magenta byte)
    "RGB168": {
        "name": "RGB168",
        "rgb": True,
        "cct_range": (2500, 8500),
        "cct_only": False,
        "light_type": 2,
    },

    # SL/SNL Series (Bi-color panels) - CCT-only lights use separate commands
    "SL80": {"name": "SL-80", "rgb": False, "cct_range": (3200, 8500), "cct_only": True, "light_type": 0},
    "SNL660": {"name": "SNL-660", "rgb": False, "cct_range": (3200, 5600), "cct_only": True, "light_type": 0},
    "SNL530": {"name": "SNL-530", "rgb": False, "cct_range": (3200, 5600), "cct_only": True, "light_type": 0},
    "SNL480": {"name": "SNL-480", "rgb": False, "cct_range": (3200, 5600), "cct_only": True, "light_type": 0},
    "SNL1320": {"name": "SNL-1320", "rgb": False, "cct_range": (3200, 5600), "cct_only": True, "light_type": 0},

    # GL Series (Key lights)
    # GL1 Pro advertises its product name instead of a numeric model code and
    # uses the standard, CCT-only protocol (separate brightness/temp packets).
    "GL1PRO": {
        "name": "GL1 Pro",
        "rgb": False,
        "cct_range": (2900, 7000),
        "cct_only": True,
        "light_type": 0,
        "use_power_commands": True,
    },
    "20220001": {"name": "GL1", "rgb": False, "cct_range": (2900, 7000), "cct_only": False, "light_type": 1},

    # CB Series - Infinity protocol
    "20220051": {"name": "CB100C", "rgb": True, "cct_range": (2700, 6500), "cct_only": False, "light_type": 1},
    "20220055": {"name": "CB300B", "rgb": False, "cct_range": (2700, 6500), "cct_only": False, "light_type": 1},

    # RGB512/RGB800 - Infinity-hybrid (type 2)
    "RGB512": {"name": "RGB512", "rgb": True, "cct_range": (2500, 10000), "cct_only": False, "light_type": 2},
    "RGB800": {"name": "RGB800", "rgb": True, "cct_range": (2500, 10000), "cct_only": False, "light_type": 2},

    # RGB1 light wand: advertises "NW-20200015&..." and only accepts Infinity commands.
    # Brightness 0 leaves its LEDs lit, so it needs real power commands. Confirmed on
    # hardware by its owner in darinlarimore/neewer-ble-homeassistant#11.
    "20200015": {
        "name": "RGB1",
        "rgb": True,
        "cct_range": (3200, 5600),
        "cct_only": False,
        "light_type": 1,
        "use_power_commands": True,
    },

    # TL120C tube (product code 20240047): standard commands, with a longer CCT packet
    # that ends in two zero bytes. Packets confirmed by an owner in keefo/NeewerLite#124.
    "20240047": {
        "name": "TL120C",
        "rgb": True,
        "cct_range": (2500, 10000),
        "cct_only": False,
        "light_type": 2,
        "cct_suffix": (0, 0),
    },

    # Light wands - Standard protocol
    # The bare "RGB1" name also matches standard-protocol lights that have no entry of
    # their own (such as RGB18 and RGB190), so it stays on the standard protocol.
    "RGB1": {"name": "RGB1", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
    "TL60": {"name": "TL60 RGB", "rgb": True, "cct_range": (2700, 6500), "cct_only": False, "light_type": 0},
}

# Default values
DEFAULT_BRIGHTNESS = 100
DEFAULT_COLOR_TEMP = 3200

# Options flow config keys
CONF_DEFAULT_BRIGHTNESS = "default_brightness"
CONF_DEFAULT_COLOR_TEMP = "default_color_temp"
CONF_DISCONNECT_AFTER = "disconnect_after"
# Replaced by disconnect_after in 0.4.0-beta.6; still read from older entries.
CONF_KEEP_CONNECTED = "keep_connected"

# Color temperature conversion
# Neewer uses a 0-100 scale internally for color temp
# We need to map Kelvin to this scale
MIN_MIREDS = 153  # ~6500K
MAX_MIREDS = 370  # ~2700K

# Connection retry settings
MAX_CONNECTION_RETRIES = 3

# Give up connecting after this many seconds. One try through a Bluetooth proxy can
# take 20 seconds, so this leaves room to try another proxy.
CONNECT_TIMEOUT = 60.0

# Seconds the Bluetooth connection stays open after the last command. Connecting takes
# seconds, a command on an open connection milliseconds. 0 closes it after every command.
DEFAULT_DISCONNECT_AFTER = 600
MAX_DISCONNECT_AFTER = 86400

# Seconds between two packets of one command
PACKET_GAP = 0.05

# Seconds a light still counts as reachable after its connection closed: it needs a
# moment before it advertises again.
REACHABLE_GRACE = 90.0
