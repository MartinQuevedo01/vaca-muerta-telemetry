"""El campo simulado, como proceso.

Contesta Modbus TCP igual que la pasarela que junta las radios de las estaciones: una sola
dirección, y cada estación con su número de unidad.
"""
import asyncio
import json
import logging
import time
from functools import partial

import aiomqtt
from pymodbus.constants import ExcCodes
from pymodbus.server import StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from . import registers, settings
from .field import Field

log = logging.getLogger(__name__)
TICK = 0.2


async def answer(field, number, function, start, address, count, current, new):
    """Pone en los registros lo que la estación tiene en este momento."""
    words = field.rtus[number].read(field.pipe, field.now)
    if words is None:
        return ExcCodes.GATEWAY_NO_RESPONSE  # la radio no contesta
    current[:] = words
    return None


async def advance(field):
    """El ducto avanza a la par del reloj."""
    while True:
        late = time.time() - field.start / 1000 - field.target
        if abs(late) > 10:  # la máquina estuvo suspendida o le cambiaron la hora: sigue desde donde estaba
            field.start += round(late * 1000)
        else:
            field.advance(late)
        await asyncio.sleep(TICK)


async def talk(field):
    """Publica lo que pasa de verdad en el caño y recibe órdenes del tablero."""
    while True:
        try:
            async with aiomqtt.Client(settings.MQTT_HOST) as mqtt:
                await mqtt.subscribe(settings.COMMANDS)
                publishing = asyncio.create_task(publish_truth(mqtt, field))
                try:
                    async for message in mqtt.messages:
                        try:
                            field.command(**json.loads(message.payload))
                        except (TypeError, ValueError) as error:
                            log.warning('Orden rechazada: %s', error)
                finally:
                    publishing.cancel()
        except aiomqtt.MqttError as error:
            log.warning('Sin MQTT: %s', error)
            await asyncio.sleep(2)


async def publish_truth(mqtt, field):
    while True:
        await mqtt.publish(settings.TRUTH, json.dumps(field.truth()))
        await asyncio.sleep(0.5)


async def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    field = Field(start=round(time.time() * 1000))
    empty = [SimData(0, values=[0] * registers.COUNT, datatype=DataType.REGISTERS)]
    devices = [SimDevice(id=number, simdata=empty, action=partial(answer, field, number)) for number in field.rtus]
    log.info('Estaciones en Modbus TCP, puerto %s', settings.MODBUS_PORT)
    await asyncio.gather(
        StartAsyncTcpServer(devices, address=('0.0.0.0', settings.MODBUS_PORT)), advance(field), talk(field))


if __name__ == '__main__':
    asyncio.run(main())
