# ============================================================
# Monkeypatch aiohttp.ClientSession to remove 'proxy' parameter
# from __init__ because livekit-agents passes it but standard
# aiohttp does not accept it in the constructor.
# ============================================================
import aiohttp
_original_client_session_init = aiohttp.ClientSession.__init__

def _patched_client_session_init(self, *args, **kwargs):
    kwargs.pop("proxy", None)
    return _original_client_session_init(self, *args, **kwargs)

aiohttp.ClientSession.__init__ = _patched_client_session_init
# ============================================================

