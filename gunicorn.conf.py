# gunicorn reads this file by itself when it starts in this folder, as Procfile
# and render.yaml do. Starting it with -c or --logger-class skips this setting,
# and the log would then hold text typed into web addresses.
logger_class = 'backend.request_log.RequestLogger'
