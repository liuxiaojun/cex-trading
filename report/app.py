import os
import socket

from flask import Flask
import config
from report.api import bp

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), 'templates')

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.register_blueprint(bp)


def run_web():
    # 标准库 HTTPServer 在绑定 0.0.0.0 时会调用 socket.getfqdn() 做反向解析。
    # 本机主机名是纯 IP 时，无 DNS 环境下这一步会阻塞约 30 秒才起监听。
    # 这里只在启动期间换掉它，不影响其它逻辑。
    original_getfqdn = socket.getfqdn
    socket.getfqdn = lambda name='': name or 'localhost'
    try:
        app.run(host=config.REPORT_HOST, port=config.REPORT_PORT,
                debug=config.WEB_DEBUG if hasattr(config, 'WEB_DEBUG') else False)
    finally:
        socket.getfqdn = original_getfqdn
