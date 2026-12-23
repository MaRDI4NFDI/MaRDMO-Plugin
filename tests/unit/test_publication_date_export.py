'''A publication date goes to the MaRDI Portal in every form it is written in (#395).

The lookups store ``YYYY-MM-DDT00:00:00Z``; an exchange document, another
program or a hand-written answer may give ``2014-12-17`` or only the year.
The export writes all of them as a valid time value with the precision of
the date, and a date it cannot read gets a check message that names the form.
'''
import pytest

from MaRDMO.core.config import get_properties
from MaRDMO.core.values import date_precision, wikibase_time
from MaRDMO.export.payload.validation import invalid_values


@pytest.mark.parametrize('text, time, precision', [
    ('2014', '+2014-00-00T00:00:00Z', 9),
    ('2014-12', '+2014-12-00T00:00:00Z', 10),
    ('2014-12-17', '+2014-12-17T00:00:00Z', 11),
    ('2014-12-17T00:00:00Z', '+2014-12-17T00:00:00Z', 11),
    ('+2014-12-17T00:00:00Z', '+2014-12-17T00:00:00Z', 11),
    (' 2014-2-3 ', '+2014-02-03T00:00:00Z', 11),
])
def test_the_export_writes_every_form_of_a_date_as_a_time_value(text, time, precision):
    assert wikibase_time(text) == time
    assert date_precision(wikibase_time(text)) == precision


@pytest.mark.parametrize('text', ['', None, '17.12.2014', 'December 2014', '2014/12/17'])
def test_a_date_in_another_form_is_not_read(text):
    assert wikibase_time(text) is None


def publication(time):
    properties = get_properties()
    return {'Item0000000001': {'id': '', 'label': 'p', 'statements': [
        [properties['publication date'], 'time', {'time': time, 'precision': 11}, []],
    ]}}, properties


def test_a_date_written_without_time_passes_the_check_of_the_export():
    assert invalid_values(*publication(wikibase_time('2014-12-17'))) == []


def test_an_unreadable_date_gets_a_message_with_the_expected_form():
    errors = invalid_values(*publication('+17.12.2014'))
    assert errors == ['"p", publication date: invalid date ("+17.12.2014"): write the date as YYYY-MM-DD']
