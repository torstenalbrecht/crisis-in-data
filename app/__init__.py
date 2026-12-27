import logging as _logging

# httpx/httpcore log every request WITH its full URL at INFO level. With the Meta API and the
# Telegram bot the access token is in the URL -> only log warnings and errors of these libraries.
for _name in ("httpx", "httpcore"):
    _logging.getLogger(_name).setLevel(_logging.WARNING)
