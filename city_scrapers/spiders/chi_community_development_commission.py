import re

from city_scrapers_core.constants import NOT_CLASSIFIED
from city_scrapers_core.spiders import CityScrapersSpider
from scrapy import Selector


class ChiCommunityDevelopmentCommissionSpider(CityScrapersSpider):
    name = "chi_community_development_commission"
    agency = "Chicago Community Development Commission"
    timezone = "America/Chicago"
    start_urls = [
        "https://www.chicago.gov/city/en/depts/dcd/community-development-commission/meetings--agendas-and-video-archives.html?wcmmode=disabled"  # noqa
    ]
    custom_settings = {
        "ROBOTSTXT_OBEY": False,
        "DEFAULT_REQUEST_HEADERS": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",  # noqa
            "Accept-Language": "en-US,en;q=0.9",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",  # noqa
        },
    }

    def parse(self, response):
        """Parse the current year's meetings, then the past years'."""
        heading = response.xpath('//h3[contains(., "Meeting Schedule")]')
        heading_text = heading.xpath("string()").get(default="").strip()
        current_year = self._parse_year(heading_text)
        current_table = heading.xpath("following::table[1]")
        self._parse_year_details(current_table, current_year)
        self._parse_past_years(response)

    def _parse_past_years(self, response):
        """Parse the meetings in each past year's accordion card."""
        for card in response.css(".accordion-item.card"):
            year_table = card.css("table")
            card_text = card.css(".cds-accordion-title::text").get(default="")
            year = self._parse_year(card_text)
            self._parse_year_details(year_table, year)

    def _parse_year_details(self, year_table, year):
        """Split each cell of the table into meetings and print them."""
        for cell in year_table.css("td"):
            pieces = re.split(r"<br\s*/?>", cell.get())
            for piece in pieces:
                texts = Selector(text=piece).css("*::text").getall()
                item_text = " ".join(" ".join(texts).split())
                if not item_text:
                    continue
                print("YEAR:", year, "| ITEM:", item_text)

    def _parse_year(self, heading_text):
        """Return the 4-digit year found in the text, or None if there isn't one."""
        match = re.search(r"\d{4}", heading_text)
        if match is None:
            return None
        return int(match.group())

    def _parse_title(self, item):
        """Parse or generate meeting title."""
        return ""

    def _parse_description(self, item):
        """Parse or generate meeting description."""
        return ""

    def _parse_classification(self, item):
        """Parse or generate classification from allowed options."""
        return NOT_CLASSIFIED

    def _parse_start(self, item):
        """Parse start datetime as a naive datetime object."""
        return None

    def _parse_end(self, item):
        """Parse end datetime as a naive datetime object. Added by pipeline if None"""
        return None

    def _parse_time_notes(self, item):
        """Parse any additional notes on the timing of the meeting"""
        return ""

    def _parse_all_day(self, item):
        """Parse or generate all-day status. Defaults to False."""
        return False

    def _parse_location(self, item):
        """Parse or generate location."""
        return {
            "address": "",
            "name": "",
        }

    def _parse_links(self, item):
        """Parse or generate links."""
        return [{"href": "", "title": ""}]

    def _parse_source(self, response):
        """Parse or generate source."""
        return response.url
