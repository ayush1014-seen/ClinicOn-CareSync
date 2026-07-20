import os
from dotenv import load_dotenv

load_dotenv()

from .settings_base import *

import dj_database_url

DATABASES["default"] = dj_database_url.parse(
    os.environ["DATABASE_URL"],
    conn_max_age=600,
    ssl_require=True,
)