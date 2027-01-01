# gunicorn reads this file by itself when it starts in this folder, as Procfile
# and render.yaml do. Starting it with -c or --logger-class skips this setting,
# and the log would then hold text typed into web addresses.
logger_class = 'backend.request_log.RequestLogger'

# gunicorn's own layout, then how long the request took and, for a POST, the
# number on its "started" line. A start with no finish is a request that is
# still running, or that was running when its worker was stopped.
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" %(M)sms %(n)s'


def pre_request(worker, req):
    # Starting gunicorn with --logger-class puts another logger here.
    if hasattr(worker.log, 'started'):
        worker.log.started(req)
