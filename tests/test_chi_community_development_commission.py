from datetime import datetime
from os.path import dirname, join

import pytest
from city_scrapers_core.constants import COMMISSION
from city_scrapers_core.items import Meeting
from city_scrapers_core.utils import file_response
from freezegun import freeze_time

from city_scrapers.spiders.chi_community_development_commission import (
    ChiCommunityDevelopmentCommissionSpider,
)

test_response = file_response(
    join(
        dirname(__file__),
        "files",
        "chi_community_development_commission.html",
    ),
    url="https://www.chicago.gov/city/en/depts/dcd/community-development-commission/meetings--agendas-and-video-archives.html?wcmmode=disabled",  # noqa
)


@pytest.fixture(scope="module")
def parsed_items():
    spider = ChiCommunityDevelopmentCommissionSpider()
    with freeze_time("2026-10-01"):
        results = list(spider.parse(test_response))
    return [item for item in results if isinstance(item, Meeting)]


def test_count(parsed_items):
    assert len(parsed_items) == 39


def test_start(parsed_items):
    assert parsed_items[0]["start"] == datetime(2026, 3, 10, 0, 0)


def test_title(parsed_items):
    assert parsed_items[0]["title"] == "Community Development Commission"


def test_status(parsed_items):
    assert parsed_items[0]["status"] == "cancelled"
    assert parsed_items[12]["status"] == "passed"


def test_location(parsed_items):
    assert (
        parsed_items[0]["location"]["address"] == "121 N LaSalle St, Chicago, IL 60602"
    )
    assert parsed_items[0]["location"]["name"] == "City Hall"


def test_links(parsed_items):
    assert len(parsed_items[0]["links"]) == 0
    assert len(parsed_items[9]["links"]) == 1
    assert len(parsed_items[12]["links"]) == 2
    assert parsed_items[12]["links"][0]["title"] == "Minutes"
    assert parsed_items[12]["links"][1]["title"] == "Video"
    assert parsed_items[12]["links"][1]["href"] == "https://youtu.be/ey8xLBdz9Rk"


def test_source(parsed_items):
    assert parsed_items[0]["source"] == test_response.url


def test_classification(parsed_items):
    assert parsed_items[0]["classification"] == COMMISSION


def test_time_notes(parsed_items):
    assert parsed_items[0]["time_notes"] == (
        "Please check the meeting source and attachments for the meeting's"
        " start time details."
    )
