"""El colector: sondea las estaciones por Modbus y publica las lecturas por MQTT.

Va cerca del ducto, del otro lado de un enlace que se corta. Por eso guarda lo que no pudo
mandar y lo manda cuando vuelve, con la hora en que se midió.
"""
import asyncio
import json
import logging
from collections import deque
from dataclasses import asdict

import aiomqtt
from pymodbus import ModbusException
from pymodbus.client import AsyncModbusTcpClient

from . import line, settings
from .registers import COUNT, decode

log = logging.getLogger(__name__)
PERIOD = 1.0
KEEP = 6 * 3600 * 4  # cuatro horas de lecturas de las seis estaciones


class Outbox:
    """Lo que falta mandar. Si se llena, se pierde lo más viejo."""

    def __init__(self, size=KEEP):
        self.messages = deque(maxlen=size)
        self.ready = asyncio.Event()

    def put(self, topic, payload):
        self.messages.append((topic, payload))
        self.ready.set()

    async def deliver(self, send):
        """Cada mensaje sale de la cola recién cuando el bróker confirmó que lo tiene."""
        while True:
            await self.ready.wait()
            while self.messages:
                message = self.messages[0]
                await send(*message)
                if self.messages and self.messages[0] is message:
                    self.messages.popleft()
            self.ready.clear()


async def poll(modbus, outbox):
    """Una vuelta por las seis estaciones, cada segundo."""
    clock = asyncio.get_running_loop().time
    after = clock()
    while True:
        for station in line.STATIONS:
            try:
                reply = await modbus.read_input_registers(0, count=COUNT, device_id=station.id)
                if not reply.isError():
                    outbox.put(f'{settings.TELEMETRY}/{station.id}', json.dumps(asdict(decode(reply.registers))))
            except ModbusException as error:
                log.warning('Modbus: %s', error)
                break  # se cortó la conexión entera: no tiene sentido seguir preguntando
            except ValueError as error:
                log.warning('Estación %s: %s', station.id, error)
        after = max(after + PERIOD, clock())
        await asyncio.sleep(after - clock())


async def publish(outbox):
    farewell = aiomqtt.Will(settings.COLLECTOR_STATUS, 'offline', qos=1, retain=True)
    while True:
        try:
            async with aiomqtt.Client(settings.MQTT_HOST, will=farewell) as mqtt:
                await mqtt.publish(settings.COLLECTOR_STATUS, 'online', qos=1, retain=True)
                await outbox.deliver(lambda topic, payload: mqtt.publish(topic, payload, qos=1))
        except aiomqtt.MqttError as error:
            log.warning('Sin MQTT, %s lecturas en espera: %s', len(outbox.messages), error)
            await asyncio.sleep(2)


async def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    outbox = Outbox()
    modbus = AsyncModbusTcpClient(settings.MODBUS_HOST, port=settings.MODBUS_PORT, timeout=2, retries=1)
    await modbus.connect()  # si no hay nadie, sigue intentando solo
    await asyncio.gather(poll(modbus, outbox), publish(outbox))


if __name__ == '__main__':
    asyncio.run(main())
