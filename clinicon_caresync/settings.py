import os

if os.getenv('CLINICON_ENV', 'development').lower() in {'prod', 'production'}:
    from .settings_prod import *  # noqa
else:
    from .settings_dev import *  # noqa
