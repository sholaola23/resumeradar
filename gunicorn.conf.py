# gunicorn reads this file by itself when it starts in this folder, as
# Procfile and render.yaml do. Only settings that must hold however the log is
# switched on belong here: GUNICORN_CMD_ARGS and the start command win over it.
logger_class = 'backend.request_log.RequestLogger'
