"""Smoke tests for kpi.logging_filters.

Standalone — no Django setup required.
"""

import logging

from kpi.logging_filters import (
    SensitiveDataFilter,
    _scrub,
    sentry_before_send,
)


def test_scrub_redacts_api_key_in_dict():
    out = _scrub({'ANTHROPIC_API_KEY': 'sk-real-key', 'safe': 'ok'})
    assert out == {'ANTHROPIC_API_KEY': '[REDACTED]', 'safe': 'ok'}


def test_scrub_redacts_token_case_insensitive():
    out = _scrub({'Auth_Token': 'abc', 'session_token': 'xyz'})
    assert out == {'Auth_Token': '[REDACTED]', 'session_token': '[REDACTED]'}


def test_scrub_redacts_submission_keys():
    out = _scrub({'submission_data': {'_id': 1, 'name': 'Alice'}, 'id': 1})
    assert out == {'submission_data': '[REDACTED]', 'id': 1}


def test_scrub_recurses_into_nested_dicts():
    out = _scrub({'context': {'extras': {'API_KEY': 'k', 'name': 'safe'}}})
    assert out == {'context': {'extras': {'API_KEY': '[REDACTED]', 'name': 'safe'}}}


def test_scrub_handles_lists_of_dicts():
    out = _scrub([{'password': 'p'}, {'safe': 'ok'}])
    assert out == [{'password': '[REDACTED]'}, {'safe': 'ok'}]


def test_scrub_depth_guard_short_circuits():
    # Build something deeper than the depth cap; just confirms no recursion error.
    deep = {'k': 'v'}
    for _ in range(20):
        deep = {'nest': deep}
    _scrub(deep)


def test_log_filter_redacts_dict_args():
    # LogRecord unwraps a single-element tuple containing a Mapping
    record = logging.LogRecord(
        name='t', level=logging.INFO, pathname='', lineno=0,
        msg='%(api_key)s', args=({'api_key': 'sk-real'},), exc_info=None,
    )
    assert SensitiveDataFilter().filter(record)
    assert record.args == {'api_key': '[REDACTED]'}


def test_log_filter_redacts_tuple_args():
    record = logging.LogRecord(
        name='t', level=logging.INFO, pathname='', lineno=0,
        msg='%s', args=({'token': 'x'}, 'plain'), exc_info=None,
    )
    SensitiveDataFilter().filter(record)
    assert record.args == ({'token': '[REDACTED]'}, 'plain')


def test_sentry_before_send_scrubs_event():
    event = {
        'message': 'oops',
        'extra': {'ANTHROPIC_API_KEY': 'sk-x', 'note': 'context'},
        'breadcrumbs': [{'data': {'password': 'p'}}],
    }
    out = sentry_before_send(event, hint={})
    assert out['extra']['ANTHROPIC_API_KEY'] == '[REDACTED]'
    assert out['extra']['note'] == 'context'
    assert out['breadcrumbs'][0]['data']['password'] == '[REDACTED]'
