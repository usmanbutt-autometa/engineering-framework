"""For the tests alone, which put this folder on PYTHONPATH: calls to Notion's API go to the stand-in at RELAY_TEST_NOTION (fake_notion.py), and those to
Slack's to the one at RELAY_TEST_SLACK (fake_slack.py). So a connector itself has no way to be sent anywhere else with somebody's token."""
import os

INSTEAD = {there: os.environ[name] for there, name in (("https://api.notion.com", "RELAY_TEST_NOTION"), ("https://slack.com/api", "RELAY_TEST_SLACK"))
           if os.environ.get(name)}
if INSTEAD:
    import urllib.request
    _real = urllib.request.Request.__init__

    def _init(self, url, *args, **more):
        for there, here in INSTEAD.items():
            url = url.replace(there, here, 1) if isinstance(url, str) and url.startswith(there) else url
        _real(self, url, *args, **more)
    urllib.request.Request.__init__ = _init
