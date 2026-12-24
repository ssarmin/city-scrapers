from datetime import datetime
from os.path import dirname, join

import pytest
from city_scrapers_core.constants import COMMISSION
from city_scrapers_core.items import Meeting
from city_scrapers_core.utils import file_response
from freezegun import freeze_time
from scrapy import Request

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

test_response_detail = file_response(
    join(
        dirname(__file__),
        "files",
        "chi_community_development_commission_detail.html",
    ),
    url="https://www.chicago.gov/city/en/depts/dcd/community-development-commission/agendas/2026/october.html",  # noqa
)


@pytest.fixture(scope="module")
def parsed_items():
    spider = ChiCommunityDevelopmentCommissionSpider()
    with freeze_time("2026-10-01"):
        results = list(spider.parse(test_response))
    return [item for item in results if isinstance(item, Meeting)]


@pytest.fixture(scope="module")
def parsed_items_request():
    spider = ChiCommunityDevelopmentCommissionSpider()
    with freeze_time("2026-10-01"):
        results = list(spider.parse(test_response))
    return [item for item in results if isinstance(item, Request)]


@pytest.fixture(scope="module")
def parsed_detail():
    spider = ChiCommunityDevelopmentCommissionSpider()
    with freeze_time("2026-10-01"):
        results = list(spider._parse_detail(test_response_detail, "Oct. 13", 2026))
    return [item for item in results if isinstance(item, Meeting)]


def test_count(parsed_items):
    assert len(parsed_items) == 39


def test_count_detail(parsed_detail):
    assert len(parsed_detail) == 1


def test_count_request(parsed_items_request):
    assert len(parsed_items_request) == 24


def test_start(parsed_items):
    assert parsed_items[0]["start"] == datetime(2026, 3, 10, 0, 0)


def test_start_detail(parsed_detail):
    assert parsed_detail[0]["start"] == datetime(2026, 10, 13, 13, 30)


def test_title(parsed_items):
    assert parsed_items[0]["title"] == "Community Development Commission"


def test_status(parsed_items):
    assert parsed_items[0]["status"] == "cancelled"
    assert parsed_items[12]["status"] == "passed"


def test_status_detail(parsed_detail):
    assert parsed_detail[0]["status"] == "tentative"


def test_location(parsed_items):
    assert (
        parsed_items[0]["location"]["address"] == "121 N LaSalle St, Chicago, IL 60602"
    )
    assert parsed_items[0]["location"]["name"] == "City Hall"


def test_location_detail(parsed_detail):
    assert (
        parsed_detail[0]["location"]["address"] == "121 N LaSalle St, Chicago, IL 60602"
    )
    assert parsed_detail[0]["location"]["name"] == "City Hall, Room 1103"


def test_links(parsed_items):
    assert len(parsed_items[0]["links"]) == 0
    assert len(parsed_items[9]["links"]) == 1
    assert len(parsed_items[12]["links"]) == 2
    assert parsed_items[12]["links"][0]["title"] == "Minutes"
    assert parsed_items[12]["links"][1]["title"] == "Video"
    assert parsed_items[12]["links"][1]["href"] == "https://youtu.be/ey8xLBdz9Rk"


def test_links_details(parsed_detail):
    assert len(parsed_detail[0]["links"]) == 2
    assert parsed_detail[0]["links"][0]["title"] == "Agenda"
    assert (
        parsed_detail[0]["links"][0]["href"]
        == "https://www.chicago.gov/content/dam/city/depts/dcd/agendas/cdc_materials/2026/1026/2026-10-13_CDCAgenda.pdf"  # noqa
    )
    assert parsed_detail[0]["links"][1]["title"] == "Video"
    assert parsed_detail[0]["links"][1]["href"] == "https://youtu.be/hOazxHPD5JI"


def test_source(parsed_items):
    assert parsed_items[0]["source"] == test_response.url


def test_source_detail(parsed_detail):
    assert parsed_detail[0]["source"] == test_response_detail.url


def test_source_request(parsed_items_request):
    assert parsed_items_request[7].url == test_response_detail.url


def test_cb_kwargs(parsed_items_request):
    assert parsed_items_request[0].cb_kwargs["year"] == 2026
    assert parsed_items_request[0].cb_kwargs["item_text"] == "Jan. 13"
    assert parsed_items_request[8].cb_kwargs["year"] == 2025
    assert parsed_items_request[8].cb_kwargs["item_text"] == "Jan. 14"


def test_callback_request(parsed_items_request):
    assert parsed_items_request[0].callback.__name__ == "_parse_detail"


def test_errorback_request(parsed_items_request):
    assert parsed_items_request[0].errback.__name__ == "_handle_error"


def test_classification(parsed_items):
    assert parsed_items[0]["classification"] == COMMISSION


def test_time_notes(parsed_items):
    assert parsed_items[0]["time_notes"] == (
        "Please check the meeting source and attachments for the meeting's"
        " start time details."
    )


def test_time_notes_detail(parsed_detail):
    assert parsed_detail[0]["time_notes"] == ""
