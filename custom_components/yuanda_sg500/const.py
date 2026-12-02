"""Constants for the Yuanda SG500 integration."""

DOMAIN = "yuanda_sg500"

CONF_MODE = "mode"
CONF_BRIDGE_URL = "bridge_url"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_LISTEN_PORT = "listen_port"
CONF_CLOUD_HOST = "cloud_host"
CONF_CLOUD_PORT = "cloud_port"

MODE_LOCAL = "local"
MODE_BRIDGE = "bridge"

DEFAULT_MODE = MODE_LOCAL
DEFAULT_BRIDGE_URL = "http://homeassistant.local:9123"
DEFAULT_SCAN_INTERVAL = 5
DEFAULT_LISTEN_PORT = 9000
DEFAULT_CLOUD_HOST = "111.230.217.138"
DEFAULT_CLOUD_PORT = 9000

FAN = "fan"
SENSOR_CO2 = "co2"
SENSOR_AIRFLOW = "airflow"
SENSOR_INDOOR_TEMP = "indoor_temp"
SENSOR_OUTDOOR_TEMP = "outdoor_temp"
SENSOR_FRESH_TEMP = "fresh_temp"
SENSOR_EXHAUST_TEMP = "exhaust_temp"

SENSOR_TYPES = {
    SENSOR_CO2: ("二氧化碳", "ppm", "mdi:molecule-co2", None),
    SENSOR_AIRFLOW: ("风量", "m³/h", "mdi:weather-windy", None),
    SENSOR_INDOOR_TEMP: ("室内温度", "°C", "mdi:home-thermometer", "temperature"),
    SENSOR_OUTDOOR_TEMP: ("室外温度", "°C", "mdi:thermometer", "temperature"),
    SENSOR_FRESH_TEMP: ("新风温度", "°C", "mdi:thermometer", "temperature"),
    SENSOR_EXHAUST_TEMP: ("排风温度", "°C", "mdi:thermometer", "temperature"),
}

MANUFACTURER = "远大"
MODEL = "SG500"
