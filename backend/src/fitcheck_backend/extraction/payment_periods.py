"""Shared grammar for explicit hourly and unsupported payment periods."""
import re

from .fields import UNSUPPORTED_PERIOD

NON_HOURLY_PERIOD = re.compile(UNSUPPORTED_PERIOD.pattern + r'|за\s+(?:день|неделю|месяц|год)\b', re.I)
HOURLY_PAYMENT = re.compile(
    r'\bhourly\s+(?:rate|budget|pay|payment)\b|\bhourly(?=\s*:|\s*[$€₽]|\s+\d)'
    r'|per\s+hour|/\s*(?:h\b|hr\b|hour\b|час)|(?:в|за)\s+час|почасов\w*', re.I)
PAYMENT_PERIOD = rf'(?:per\s+hour|/\s*(?:hour|hr|h|час)\b|(?:в|за)\s+час|{NON_HOURLY_PERIOD.pattern})'
PERIOD_ONLY = re.compile(rf'{PAYMENT_PERIOD}\s*[.!]?\s*', re.I)
PERIOD_PREFIX = re.compile(PAYMENT_PERIOD, re.I)
