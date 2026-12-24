import os

MQTT_HOST = os.environ.get('MQTT_HOST', 'localhost')
MODBUS_HOST = os.environ.get('MODBUS_HOST', 'localhost')
MODBUS_PORT = int(os.environ.get('MODBUS_PORT', '5020'))
DATABASE_URL = os.environ.get('DATABASE_URL', 'postgresql://postgres@localhost/telemetry')
KEEP_DAYS = int(os.environ.get('KEEP_DAYS', '90'))

TELEMETRY = 'vmt/telemetry'          # + /número de estación
COLLECTOR_STATUS = 'vmt/status/collector'
COMMANDS = 'vmt/field/command'       # solo los entiende el campo simulado
TRUTH = 'vmt/field/truth'
