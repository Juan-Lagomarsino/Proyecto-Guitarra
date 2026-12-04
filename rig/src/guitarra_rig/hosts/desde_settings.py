"""Arma la ConfigAudio desde la configuración del Rig (el contrato no depende de config)."""

from guitarra_rig.config import RigSettings
from guitarra_rig.hosts.contrato import ConfigAudio


def config_audio_desde_settings(settings: RigSettings) -> ConfigAudio:
    return ConfigAudio(
        driver=settings.asio_driver,
        frecuencia=settings.sample_rate,
        buffer=settings.buffer_size,
        canal_guitarra=settings.guitar_channel,
        canal_microfono=settings.mic_channel,
        canales_salida=settings.output_channels,
    )
