r"""sonomill/settings/helpers.py - the Ask box, and the models that single jobs use (24 Dec 2026, roadmap 78f).

Shown on Settings > AI models under the services. An empty model box means the usual model, which the page names. An address
only counts while the job talks to its own model; when Settings > AI models puts a cloud service in the playlist box's order,
that service's own address is used for it (sonomill/mixes/playlistbox.py ai_order).
"""
from sonomill.settings.fields import Field, Fields


def _model(v):
    from sonomill.models import services
    return services.check_model(v)


def _address(v):
    from sonomill.models import services
    return services.check_url(v)


ADDRESSES = ("playlist_box.model_url", "playlist_box.big_model_url")


def settings():
    from sonomill.mixes import playlistbox
    box = playlistbox.DEFAULTS
    return Fields(
        Field("assistant.enabled", "Ask box", "switch", True, "SONO_ASSISTANT"),
        Field("assistant.wake", "start the model when the Ask box needs it", "switch", True),
        Field("assistant.wake_idle_min", "minutes before the Ask box's model is unloaded", "number", 30, lo=5, hi=1440),
        Field("assistant.model", "Ask box model", "text", "", check=_model),
        Field("cover_vision_model", "model that checks AI covers", "text", "", check=_model),
        Field("playlist_box.model", "playlist box model", "text", box["model"], check=_model),
        Field("playlist_box.model_url", "playlist box model address", "text", box["model_url"], check=_address),
        Field("playlist_box.big_model", "playlist box, bigger model", "text", box["big_model"], check=_model),
        Field("playlist_box.big_model_url", "playlist box, bigger model address", "text", box["big_model_url"], check=_address))
