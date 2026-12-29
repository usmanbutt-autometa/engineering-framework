"""For the tests alone, which put this folder on PYTHONPATH: calls to Notion's API go to the stand-in at RELAY_TEST_NOTION (fake_notion.py).
So the connector itself has no way to be sent anywhere else with somebody's token."""
import os

if os.environ.get("RELAY_TEST_NOTION"):
    import urllib.request
    _real = urllib.request.Request.__init__

    def _init(self, url, *args, **more):
        _real(self, url.replace("https://api.notion.com", os.environ["RELAY_TEST_NOTION"], 1) if isinstance(url, str) else url, *args, **more)
    urllib.request.Request.__init__ = _init
