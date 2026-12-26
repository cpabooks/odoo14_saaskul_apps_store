from . import models
from . import wizard
from . import controllers


def post_init_hook(env):
    env['enquiry.setup'].after_install()
