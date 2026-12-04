import pytest

from guitarra_rig.errores import ErrorDeHost
from guitarra_rig.hosts.carla_osc import ClienteOsc


def test_un_error_de_socket_al_enviar_sube_como_error_de_host():
    cliente = ClienteOsc(22752)
    cliente.cerrar()
    with pytest.raises(ErrorDeHost, match="set_active"):
        cliente.set_active(0, True)
