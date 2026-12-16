"""Render the matrix fields that GitHub evaluates and reject escaped expressions."""

from pathlib import Path
import re

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / '.github/workflows/ci.yml'


def render(text):
    job = yaml.safe_load(text)['jobs']['checks']
    cache = next(step for step in job['steps'] if step.get('uses', '').startswith('actions/cache@'))
    rows = []
    for entry in job['strategy']['matrix']['include']:
        row = []
        for value in (job['name'], job['container'], cache['with']['key']):
            value = re.sub(r'\$\{\{ matrix\.(\w+) \}\}', lambda match, entry=entry: entry[match[1]], value)
            row.append(re.sub(r"\$\{\{ hashFiles\('requirements\.yml'\) \}\}", 'HASH', value))
        rows.append(tuple(row))
    if any('\\' in value or '${{' in value for row in rows for value in row):
        raise ValueError('Unrendered workflow expression')
    return rows


def test_matrix_renders_three_distinct_jobs():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert '\\${{' not in text
    assert render(text) == [
        ('Ubuntu', '', 'galaxy-Ubuntu-HASH'),
        ('Debian 12', 'debian:12', 'galaxy-Debian 12-HASH'),
        ('Debian 13', 'debian:13', 'galaxy-Debian 13-HASH'),
    ]


@pytest.mark.parametrize('field', ['name: ', 'container: ', 'key: galaxy-'])
def test_escaped_expression_is_detected(field):
    text = WORKFLOW.read_text(encoding='utf-8')
    broken = text.replace(field + '${{', field + '\\${{', 1)
    assert broken != text
    with pytest.raises(ValueError, match='Unrendered'):
        render(broken)
