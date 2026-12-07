"""Loopback-published synthetic Mac preview; TLS terminates here, not a proxy."""
bind = "0.0.0.0:58443"
workers = 1
worker_class = "sync"
timeout = 60
worker_tmp_dir = "/tmp"
certfile = "/run/boxtrack/tls.crt"
keyfile = "/run/boxtrack/tls.key"
# Never derive TLS or WSGI state from client-supplied proxy headers.
forwarded_allow_ips = ""
secure_scheme_headers = {}
forwarder_headers = ""
proxy_protocol = False
accesslog = None
errorlog = "-"
