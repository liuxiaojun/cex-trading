from flask import Flask
import os
import config
from report.api import bp

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), 'templates')

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.register_blueprint(bp)


def run_web():
    app.run(host=config.REPORT_HOST, port=config.REPORT_PORT,
            debug=config.WEB_DEBUG if hasattr(config, 'WEB_DEBUG') else False)
